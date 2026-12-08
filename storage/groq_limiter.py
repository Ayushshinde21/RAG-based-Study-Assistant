"""Cross-instance Groq request limiter backed by the configured shared database."""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
from pathlib import Path

from storage.database import postgres_connection, postgres_enabled

_INITIALIZED_CONFIG = None


def _sqlite_connection():
    path = os.getenv("STUDY_CONTENT_DB_PATH", "study_content.sqlite3")
    Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize_groq_limiter() -> None:
    global _INITIALIZED_CONFIG
    config = (postgres_enabled(), os.getenv("STUDY_CONTENT_DB_PATH", "study_content.sqlite3"))
    if _INITIALIZED_CONFIG == config:
        return
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS study_groq_scheduler_state (lock_id INTEGER PRIMARY KEY, cooldown_until DOUBLE PRECISION NOT NULL DEFAULT 0)")
            conn.execute("INSERT INTO study_groq_scheduler_state(lock_id,cooldown_until) VALUES (1,0) ON CONFLICT(lock_id) DO NOTHING")
            conn.execute("""CREATE TABLE IF NOT EXISTS study_groq_request_slots (
                request_id TEXT PRIMARY KEY,
                created_at DOUBLE PRECISION NOT NULL,
                reserved_tokens INTEGER NOT NULL,
                actual_tokens INTEGER,
                status TEXT NOT NULL,
                lease_until DOUBLE PRECISION,
                started_at DOUBLE PRECISION,
                provider_status INTEGER
            )""")
            conn.execute("ALTER TABLE study_groq_request_slots ADD COLUMN IF NOT EXISTS started_at DOUBLE PRECISION")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_groq_slots_usage ON study_groq_request_slots(status, started_at)")
        _INITIALIZED_CONFIG = config
        return
    conn = _sqlite_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS study_groq_scheduler_state (
                lock_id INTEGER PRIMARY KEY,
                cooldown_until REAL NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO study_groq_scheduler_state(lock_id,cooldown_until) VALUES (1,0);
            CREATE TABLE IF NOT EXISTS study_groq_request_slots (
                request_id TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                reserved_tokens INTEGER NOT NULL,
                actual_tokens INTEGER,
                status TEXT NOT NULL,
                lease_until REAL,
                started_at REAL,
                provider_status INTEGER
            );
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(study_groq_request_slots)")}
        if "started_at" not in columns:
            conn.execute("ALTER TABLE study_groq_request_slots ADD COLUMN started_at REAL")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_study_groq_slots_usage ON study_groq_request_slots(status, started_at)")
    finally:
        conn.close()
    _INITIALIZED_CONFIG = config


def create_waiting_slot(reserved_tokens: int) -> str:
    initialize_groq_limiter()
    request_id = uuid.uuid4().hex
    now = time.time()
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("INSERT INTO study_groq_request_slots(request_id,created_at,reserved_tokens,status) VALUES (%s,%s,%s,'waiting')", (request_id, now, int(reserved_tokens)))
    else:
        conn = _sqlite_connection()
        try:
            conn.execute("INSERT INTO study_groq_request_slots(request_id,created_at,reserved_tokens,status) VALUES (?,?,?,'waiting')", (request_id, now, int(reserved_tokens)))
        finally:
            conn.close()
    return request_id


def try_acquire_slot(
    request_id: str, *, tpm: int, tpd: int, rpm: int, rpd: int, lease_seconds: int,
    max_inflight: int = 1,
) -> tuple[bool, float, str | None]:
    """Atomically admit the oldest waiter within shared token, RPM and concurrency budgets."""
    max_inflight = max(1, min(4, int(max_inflight)))
    now = time.time()
    minute_cutoff = now - 60
    day_cutoff = now - 86400

    if postgres_enabled():
        with postgres_connection() as conn:
            state = conn.execute("SELECT cooldown_until FROM study_groq_scheduler_state WHERE lock_id=1 FOR UPDATE").fetchone()
            cooldown_until = float(state["cooldown_until"] or 0)
            conn.execute("UPDATE study_groq_request_slots SET status='done', actual_tokens=reserved_tokens WHERE status='in_flight' AND lease_until <= %s", (now,))
            conn.execute("DELETE FROM study_groq_request_slots WHERE COALESCE(started_at,created_at) < %s AND status IN ('done','cancelled','failed')", (day_cutoff,))
            stale_wait_seconds = max(60, int(os.getenv("GROQ_QUEUE_WAIT_SECONDS", "1800")))
            conn.execute("DELETE FROM study_groq_request_slots WHERE status='waiting' AND created_at < %s", (now - stale_wait_seconds,))
            ticket = conn.execute("SELECT * FROM study_groq_request_slots WHERE request_id=%s", (request_id,)).fetchone()
            if not ticket or ticket["status"] != "waiting":
                return False, 0.2, "The Groq request reservation is no longer active."
            if float(ticket["reserved_tokens"]) > tpm:
                conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=%s", (request_id,))
                return False, 0, "This AI request is larger than the configured per-minute token budget. Reduce its context size."
            if float(ticket["reserved_tokens"]) > tpd:
                conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=%s", (request_id,))
                return False, 0, "This AI request is larger than the configured daily token budget."
            daily = conn.execute("SELECT COALESCE(SUM(COALESCE(actual_tokens,reserved_tokens)),0) AS tokens, COUNT(*) AS requests FROM study_groq_request_slots WHERE started_at>%s AND status IN ('in_flight','done')", (day_cutoff,)).fetchone()
            if int(daily["tokens"] or 0) + int(ticket["reserved_tokens"]) > tpd:
                conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=%s", (request_id,))
                return False, 0, "The application's daily Groq token safety budget has been reached. Try again after the daily window resets."
            if int(daily["requests"] or 0) >= rpd:
                conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=%s", (request_id,))
                return False, 0, "The application's daily Groq request safety budget has been reached. Try again after the daily request window resets."
            head = conn.execute("SELECT request_id FROM study_groq_request_slots WHERE status='waiting' ORDER BY created_at,request_id LIMIT 1").fetchone()
            inflight = conn.execute("SELECT COUNT(*) AS active FROM study_groq_request_slots WHERE status='in_flight' AND lease_until>%s", (now,)).fetchone()
            minute = conn.execute("SELECT COALESCE(SUM(COALESCE(actual_tokens,reserved_tokens)),0) AS tokens, COUNT(*) AS requests, MIN(started_at) AS oldest FROM study_groq_request_slots WHERE started_at>%s AND status IN ('in_flight','done')", (minute_cutoff,)).fetchone()
            wait = max(0.0, cooldown_until - now)
            if int(minute["tokens"] or 0) + int(ticket["reserved_tokens"]) > tpm and minute["oldest"] is not None:
                wait = max(wait, float(minute["oldest"]) + 60 - now)
            if int(minute["requests"] or 0) >= rpm and minute["oldest"] is not None:
                wait = max(wait, float(minute["oldest"]) + 60 - now)
            active_requests = int(inflight["active"] or 0)
            if head and head["request_id"] == request_id and active_requests < max_inflight and wait <= 0:
                lease = now + lease_seconds
                conn.execute("UPDATE study_groq_request_slots SET status='in_flight', lease_until=%s, started_at=%s WHERE request_id=%s", (lease, now, request_id))
                return True, 0, None
            return False, max(0.2, min(wait if wait > 0 else 0.5, 2.0)), None

    conn = _sqlite_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT cooldown_until FROM study_groq_scheduler_state WHERE lock_id=1").fetchone()
        cooldown_until = float(row[0] or 0)
        conn.execute("UPDATE study_groq_request_slots SET status='done', actual_tokens=reserved_tokens WHERE status='in_flight' AND lease_until <= ?", (now,))
        conn.execute("DELETE FROM study_groq_request_slots WHERE COALESCE(started_at,created_at) < ? AND status IN ('done','cancelled','failed')", (day_cutoff,))
        stale_wait_seconds = max(60, int(os.getenv("GROQ_QUEUE_WAIT_SECONDS", "1800")))
        conn.execute("DELETE FROM study_groq_request_slots WHERE status='waiting' AND created_at < ?", (now - stale_wait_seconds,))
        ticket = conn.execute("SELECT * FROM study_groq_request_slots WHERE request_id=?", (request_id,)).fetchone()
        if not ticket or ticket["status"] != "waiting":
            conn.commit()
            return False, 0.2, "The Groq request reservation is no longer active."
        reserved = int(ticket["reserved_tokens"])
        if reserved > tpm or reserved > tpd:
            conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=?", (request_id,))
            conn.commit()
            return False, 0, "This AI request is larger than the configured Groq token budget. Reduce its context size."
        daily = conn.execute("SELECT COALESCE(SUM(COALESCE(actual_tokens,reserved_tokens)),0), COUNT(*) FROM study_groq_request_slots WHERE started_at>? AND status IN ('in_flight','done')", (day_cutoff,)).fetchone()
        if int(daily[0]) + reserved > tpd:
            conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=?", (request_id,))
            conn.commit()
            return False, 0, "The application's daily Groq token safety budget has been reached. Try again after the daily window resets."
        if int(daily[1]) >= rpd:
            conn.execute("UPDATE study_groq_request_slots SET status='failed' WHERE request_id=?", (request_id,))
            conn.commit()
            return False, 0, "The application's daily Groq request safety budget has been reached. Try again after the daily request window resets."
        head = conn.execute("SELECT request_id FROM study_groq_request_slots WHERE status='waiting' ORDER BY created_at,request_id LIMIT 1").fetchone()
        inflight = conn.execute("SELECT COUNT(*) FROM study_groq_request_slots WHERE status='in_flight' AND lease_until>?", (now,)).fetchone()
        minute = conn.execute("SELECT COALESCE(SUM(COALESCE(actual_tokens,reserved_tokens)),0), COUNT(*), MIN(started_at) FROM study_groq_request_slots WHERE started_at>? AND status IN ('in_flight','done')", (minute_cutoff,)).fetchone()
        wait = max(0.0, cooldown_until - now)
        if int(minute[0]) + reserved > tpm and minute[2] is not None:
            wait = max(wait, float(minute[2]) + 60 - now)
        if int(minute[1]) >= rpm and minute[2] is not None:
            wait = max(wait, float(minute[2]) + 60 - now)
        if head and head[0] == request_id and int(inflight[0] or 0) < max_inflight and wait <= 0:
            conn.execute("UPDATE study_groq_request_slots SET status='in_flight', lease_until=?, started_at=? WHERE request_id=?", (now + lease_seconds, now, request_id))
            conn.commit()
            return True, 0, None
        conn.commit()
        return False, max(0.2, min(wait if wait > 0 else 0.5, 2.0)), None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def finish_slot(request_id: str, *, actual_tokens: int | None = None, status_code: int | None = None, cooldown_seconds: float = 0) -> None:
    now = time.time()
    if postgres_enabled():
        with postgres_connection() as conn:
            if status_code in {400, 401, 403, 404}:
                actual_tokens = 0
            conn.execute("UPDATE study_groq_request_slots SET status='done', actual_tokens=COALESCE(%s,reserved_tokens), provider_status=%s, lease_until=NULL WHERE request_id=%s", (actual_tokens, status_code, request_id))
            if cooldown_seconds > 0:
                conn.execute("UPDATE study_groq_scheduler_state SET cooldown_until=GREATEST(cooldown_until,%s) WHERE lock_id=1", (now + min(cooldown_seconds, 86400),))
        return
    conn = _sqlite_connection()
    try:
        if status_code in {400, 401, 403, 404}:
            actual_tokens = 0
        conn.execute("UPDATE study_groq_request_slots SET status='done', actual_tokens=COALESCE(?,reserved_tokens), provider_status=?, lease_until=NULL WHERE request_id=?", (actual_tokens, status_code, request_id))
        if cooldown_seconds > 0:
            conn.execute("UPDATE study_groq_scheduler_state SET cooldown_until=MAX(cooldown_until,?) WHERE lock_id=1", (now + min(cooldown_seconds, 86400),))
    finally:
        conn.close()


def cancel_slot(request_id: str) -> None:
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("UPDATE study_groq_request_slots SET status='cancelled', lease_until=NULL WHERE request_id=%s AND status='waiting'", (request_id,))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("UPDATE study_groq_request_slots SET status='cancelled', lease_until=NULL WHERE request_id=? AND status='waiting'", (request_id,))
    finally:
        conn.close()
