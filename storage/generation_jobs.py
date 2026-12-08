"""Durable, database-backed generation job queue (SQLite locally, PostgreSQL on Cloud Run)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from storage.database import postgres_connection, postgres_enabled

_INITIALIZED_CONFIG = None


class GenerationJobQueueFull(RuntimeError):
    pass


class GenerationJobLimitReached(RuntimeError):
    pass


def _sqlite_connection():
    path = os.getenv("STUDY_CONTENT_DB_PATH", "study_content.sqlite3")
    Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize_generation_jobs() -> None:
    global _INITIALIZED_CONFIG
    config = (postgres_enabled(), os.getenv("STUDY_CONTENT_DB_PATH", "study_content.sqlite3"))
    if _INITIALIZED_CONFIG == config:
        return
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS study_generation_jobs (
                job_id TEXT PRIMARY KEY,
                owner_user_id BIGINT NOT NULL,
                lecture_id TEXT NOT NULL,
                job_type TEXT NOT NULL,
                request_json TEXT NOT NULL,
                dedupe_key TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                last_error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                available_at DOUBLE PRECISION NOT NULL,
                lease_until DOUBLE PRECISION,
                created_at DOUBLE PRECISION NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL,
                started_at DOUBLE PRECISION,
                finished_at DOUBLE PRECISION
            )""")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_claim ON study_generation_jobs(status, available_at, created_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_owner ON study_generation_jobs(owner_user_id, status, created_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_dedupe ON study_generation_jobs(dedupe_key, status)")
            conn.execute("""CREATE TABLE IF NOT EXISTS study_generation_checkpoints (
                job_id TEXT NOT NULL,
                checkpoint_key TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL,
                PRIMARY KEY(job_id, checkpoint_key)
            )""")
            conn.execute("CREATE TABLE IF NOT EXISTS study_generation_queue_lock (lock_id INTEGER PRIMARY KEY, touched_at DOUBLE PRECISION NOT NULL)")
            conn.execute("INSERT INTO study_generation_queue_lock(lock_id, touched_at) VALUES (1, %s) ON CONFLICT(lock_id) DO NOTHING", (time.time(),))
        _INITIALIZED_CONFIG = config
        return

    conn = _sqlite_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS study_generation_jobs (
                job_id TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL,
                lecture_id TEXT NOT NULL,
                job_type TEXT NOT NULL,
                request_json TEXT NOT NULL,
                dedupe_key TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                last_error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                available_at REAL NOT NULL,
                lease_until REAL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL
            );
            CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_claim ON study_generation_jobs(status, available_at, created_at);
            CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_owner ON study_generation_jobs(owner_user_id, status, created_at);
            CREATE INDEX IF NOT EXISTS idx_study_generation_jobs_dedupe ON study_generation_jobs(dedupe_key, status);
            CREATE TABLE IF NOT EXISTS study_generation_checkpoints (
                job_id TEXT NOT NULL,
                checkpoint_key TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(job_id, checkpoint_key)
            );
            CREATE TABLE IF NOT EXISTS study_generation_queue_lock (
                lock_id INTEGER PRIMARY KEY,
                touched_at REAL NOT NULL
            );
            INSERT OR IGNORE INTO study_generation_queue_lock(lock_id, touched_at) VALUES (1, 0);
        """)
    finally:
        conn.close()
    _INITIALIZED_CONFIG = config


def _decode(row) -> dict | None:
    if not row:
        return None
    item = dict(row)
    try:
        item["request"] = json.loads(item.pop("request_json") or "{}")
    except (TypeError, ValueError):
        item["request"] = {}
        item.pop("request_json", None)
    raw_result = item.pop("result_json", None)
    try:
        item["result"] = json.loads(raw_result) if raw_result else None
    except (TypeError, ValueError):
        item["result"] = None
    return item


def create_generation_job(
    *, owner_user_id: int, lecture_id: str, job_type: str,
    request: dict[str, Any], dedupe_key: str,
) -> tuple[dict, bool]:
    """Create a queued job or return the active equivalent for the same user."""
    initialize_generation_jobs()
    now = time.time()
    job_id = uuid.uuid4().hex
    request_json = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    per_user = max(1, int(os.getenv("GENERATION_MAX_ACTIVE_JOBS_PER_USER", "3")))
    total = max(1, int(os.getenv("GENERATION_MAX_ACTIVE_JOBS_TOTAL", "30")))
    retention = max(3600, int(os.getenv("JOB_RETENTION_SECONDS", "86400")))

    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("SELECT lock_id FROM study_generation_queue_lock WHERE lock_id = 1 FOR UPDATE").fetchone()
            conn.execute("DELETE FROM study_generation_jobs WHERE status IN ('done','error') AND finished_at < %s", (now - retention,))
            existing = conn.execute("""SELECT * FROM study_generation_jobs
                WHERE owner_user_id = %s AND dedupe_key = %s AND status IN ('queued','running')
                ORDER BY created_at LIMIT 1""", (int(owner_user_id), dedupe_key)).fetchone()
            if existing:
                return _decode(existing), True
            active_total = conn.execute("SELECT COUNT(*) AS n FROM study_generation_jobs WHERE status IN ('queued','running')").fetchone()["n"]
            if active_total >= total:
                raise GenerationJobQueueFull("The AI generation queue is full. Your request has not been lost; retry after a current job finishes.")
            active_user = conn.execute("SELECT COUNT(*) AS n FROM study_generation_jobs WHERE owner_user_id = %s AND status IN ('queued','running')", (int(owner_user_id),)).fetchone()["n"]
            if active_user >= per_user:
                raise GenerationJobLimitReached("You already have several AI generation jobs queued. Wait for one to finish before starting another.")
            conn.execute("""INSERT INTO study_generation_jobs
                (job_id, owner_user_id, lecture_id, job_type, request_json, dedupe_key, status, stage, progress,
                 attempts, max_attempts, available_at, created_at, updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,'queued','Waiting in the AI generation queue',0,0,3,%s,%s,%s)""",
                (job_id, int(owner_user_id), str(lecture_id), job_type, request_json, dedupe_key, now, now, now))
            row = conn.execute("SELECT * FROM study_generation_jobs WHERE job_id = %s", (job_id,)).fetchone()
        return _decode(row), False

    conn = _sqlite_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM study_generation_jobs WHERE status IN ('done','error') AND finished_at < ?", (now - retention,))
        existing = conn.execute("""SELECT * FROM study_generation_jobs
            WHERE owner_user_id = ? AND dedupe_key = ? AND status IN ('queued','running')
            ORDER BY created_at LIMIT 1""", (int(owner_user_id), dedupe_key)).fetchone()
        if existing:
            conn.commit()
            return _decode(existing), True
        active_total = conn.execute("SELECT COUNT(*) FROM study_generation_jobs WHERE status IN ('queued','running')").fetchone()[0]
        if active_total >= total:
            raise GenerationJobQueueFull("The AI generation queue is full. Your request has not been lost; retry after a current job finishes.")
        active_user = conn.execute("SELECT COUNT(*) FROM study_generation_jobs WHERE owner_user_id = ? AND status IN ('queued','running')", (int(owner_user_id),)).fetchone()[0]
        if active_user >= per_user:
            raise GenerationJobLimitReached("You already have several AI generation jobs queued. Wait for one to finish before starting another.")
        conn.execute("""INSERT INTO study_generation_jobs
            (job_id, owner_user_id, lecture_id, job_type, request_json, dedupe_key, status, stage, progress,
             attempts, max_attempts, available_at, created_at, updated_at)
            VALUES (?,?,?,?,?,?,'queued','Waiting in the AI generation queue',0,0,3,?,?,?)""",
            (job_id, int(owner_user_id), str(lecture_id), job_type, request_json, dedupe_key, now, now, now))
        row = conn.execute("SELECT * FROM study_generation_jobs WHERE job_id = ?", (job_id,)).fetchone()
        conn.commit()
        return _decode(row), False
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_generation_job(job_id: str) -> dict | None:
    initialize_generation_jobs()
    if postgres_enabled():
        with postgres_connection() as conn:
            row = conn.execute("SELECT * FROM study_generation_jobs WHERE job_id = %s", (job_id,)).fetchone()
        return _decode(row)
    conn = _sqlite_connection()
    try:
        return _decode(conn.execute("SELECT * FROM study_generation_jobs WHERE job_id = ?", (job_id,)).fetchone())
    finally:
        conn.close()


def claim_next_generation_job(*, lease_seconds: int = 300, max_running: int = 3) -> dict | None:
    """Claim one FIFO job; Postgres claims are safe across independent instances."""
    initialize_generation_jobs()
    now = time.time()
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("SELECT lock_id FROM study_generation_queue_lock WHERE lock_id = 1 FOR UPDATE").fetchone()
            running = conn.execute("SELECT COUNT(*) AS n FROM study_generation_jobs WHERE status='running' AND lease_until > %s", (now,)).fetchone()["n"]
            if running >= max_running:
                return None
            row = conn.execute("""SELECT * FROM study_generation_jobs
                WHERE (status='queued' AND available_at <= %s) OR (status='running' AND lease_until <= %s)
                ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED""", (now, now)).fetchone()
            if not row:
                return None
            item = dict(row)
            if int(item.get("attempts") or 0) >= int(item.get("max_attempts") or 3):
                conn.execute("UPDATE study_generation_jobs SET status='error', stage='Generation could not be recovered', error=COALESCE(last_error,'The generation worker stopped repeatedly.'), finished_at=%s, updated_at=%s WHERE job_id=%s", (now, now, item["job_id"]))
                return None
            conn.execute("""UPDATE study_generation_jobs SET status='running', stage='Starting generation',
                progress=GREATEST(progress, 1), attempts=attempts+1, lease_until=%s,
                started_at=COALESCE(started_at,%s), updated_at=%s WHERE job_id=%s""",
                (now + lease_seconds, now, now, item["job_id"]))
            claimed = conn.execute("SELECT * FROM study_generation_jobs WHERE job_id=%s", (item["job_id"],)).fetchone()
        return _decode(claimed)

    conn = _sqlite_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        running = conn.execute("SELECT COUNT(*) FROM study_generation_jobs WHERE status='running' AND lease_until > ?", (now,)).fetchone()[0]
        if running >= max_running:
            conn.commit()
            return None
        row = conn.execute("""SELECT * FROM study_generation_jobs
            WHERE (status='queued' AND available_at <= ?) OR (status='running' AND lease_until <= ?)
            ORDER BY created_at LIMIT 1""", (now, now)).fetchone()
        if not row:
            conn.commit()
            return None
        item = dict(row)
        if int(item.get("attempts") or 0) >= int(item.get("max_attempts") or 3):
            conn.execute("UPDATE study_generation_jobs SET status='error', stage='Generation could not be recovered', error=COALESCE(last_error,'The generation worker stopped repeatedly.'), finished_at=?, updated_at=? WHERE job_id=?", (now, now, item["job_id"]))
            conn.commit()
            return None
        conn.execute("""UPDATE study_generation_jobs SET status='running', stage='Starting generation',
            progress=MAX(progress,1), attempts=attempts+1, lease_until=?,
            started_at=COALESCE(started_at,?), updated_at=? WHERE job_id=?""",
            (now + lease_seconds, now, now, item["job_id"]))
        claimed = conn.execute("SELECT * FROM study_generation_jobs WHERE job_id=?", (item["job_id"],)).fetchone()
        conn.commit()
        return _decode(claimed)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def heartbeat_generation_job(job_id: str, *, lease_seconds: int = 300) -> None:
    now = time.time()
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("UPDATE study_generation_jobs SET lease_until=%s, updated_at=%s WHERE job_id=%s AND status='running'", (now + lease_seconds, now, job_id))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("UPDATE study_generation_jobs SET lease_until=?, updated_at=? WHERE job_id=? AND status='running'", (now + lease_seconds, now, job_id))
    finally:
        conn.close()


def update_generation_job(job_id: str, *, stage: str, progress: int) -> None:
    now = time.time()
    safe_progress = max(0, min(99, int(progress)))
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("UPDATE study_generation_jobs SET stage=%s, progress=GREATEST(progress,%s), updated_at=%s WHERE job_id=%s AND status='running'", (str(stage)[:240], safe_progress, now, job_id))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("UPDATE study_generation_jobs SET stage=?, progress=MAX(progress,?), updated_at=? WHERE job_id=? AND status='running'", (str(stage)[:240], safe_progress, now, job_id))
    finally:
        conn.close()


def complete_generation_job(job_id: str, result: dict[str, Any]) -> None:
    now = time.time()
    result_json = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("UPDATE study_generation_jobs SET status='done', stage='Completed', progress=100, result_json=%s, error=NULL, lease_until=NULL, finished_at=%s, updated_at=%s WHERE job_id=%s AND status='running'", (result_json, now, now, job_id))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("UPDATE study_generation_jobs SET status='done', stage='Completed', progress=100, result_json=?, error=NULL, lease_until=NULL, finished_at=?, updated_at=? WHERE job_id=? AND status='running'", (result_json, now, now, job_id))
    finally:
        conn.close()


def defer_generation_job(job_id: str, *, reason: str, retry_delay: int = 15) -> None:
    """Return a job to the queue when local Groq capacity is temporarily busy.

    Capacity waits are scheduling delays, not failed generation attempts. Undo
    the claim increment so repeated quota waits cannot exhaust max_attempts.
    Completed map/reduce checkpoints are deliberately retained.
    """
    now = time.time()
    available_at = now + max(2, min(int(retry_delay), 300))
    safe_reason = str(reason)[:2000]
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute(
                """UPDATE study_generation_jobs
                   SET status='queued', stage='Waiting for Groq request capacity',
                       attempts=GREATEST(0, attempts - 1), error=NULL, last_error=%s,
                       available_at=%s, lease_until=NULL, updated_at=%s
                   WHERE job_id=%s AND status='running'""",
                (safe_reason, available_at, now, job_id),
            )
        return

    conn = _sqlite_connection()
    try:
        conn.execute(
            """UPDATE study_generation_jobs
               SET status='queued', stage='Waiting for Groq request capacity',
                   attempts=MAX(0, attempts - 1), error=NULL, last_error=?,
                   available_at=?, lease_until=NULL, updated_at=?
               WHERE job_id=? AND status='running'""",
            (safe_reason, available_at, now, job_id),
        )
    finally:
        conn.close()


def fail_generation_job(job_id: str, *, error: str, retryable: bool = False, retry_delay: int = 20) -> None:
    now = time.time()
    safe_error = str(error)[:2000]
    retry_after = now + max(1, min(int(retry_delay), 600))
    if postgres_enabled():
        with postgres_connection() as conn:
            row = conn.execute("SELECT attempts, max_attempts FROM study_generation_jobs WHERE job_id=%s", (job_id,)).fetchone()
            can_retry = bool(retryable and row and int(row["attempts"]) < int(row["max_attempts"]))
            if can_retry:
                conn.execute("UPDATE study_generation_jobs SET status='queued', stage='Recovering after a temporary AI-service error', error=NULL, last_error=%s, available_at=%s, lease_until=NULL, updated_at=%s WHERE job_id=%s", (safe_error, retry_after, now, job_id))
            else:
                conn.execute("UPDATE study_generation_jobs SET status='error', stage='Generation failed', error=%s, last_error=%s, lease_until=NULL, finished_at=%s, updated_at=%s WHERE job_id=%s", (safe_error, safe_error, now, now, job_id))
                conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id=%s", (job_id,))
        return
    conn = _sqlite_connection()
    try:
        row = conn.execute("SELECT attempts, max_attempts FROM study_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
        can_retry = bool(retryable and row and int(row["attempts"]) < int(row["max_attempts"]))
        if can_retry:
            conn.execute("UPDATE study_generation_jobs SET status='queued', stage='Recovering after a temporary AI-service error', error=NULL, last_error=?, available_at=?, lease_until=NULL, updated_at=? WHERE job_id=?", (safe_error, retry_after, now, job_id))
        else:
            conn.execute("UPDATE study_generation_jobs SET status='error', stage='Generation failed', error=?, last_error=?, lease_until=NULL, finished_at=?, updated_at=? WHERE job_id=?", (safe_error, safe_error, now, now, job_id))
            conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id=?", (job_id,))
    finally:
        conn.close()


def cancel_generation_jobs_for_lecture(lecture_id: str) -> None:
    """Stop queued work for a deleted lecture and prevent late workers overwriting it."""
    initialize_generation_jobs()
    now = time.time()
    message = "This lecture was deleted while AI generation was in progress."
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("UPDATE study_generation_jobs SET status='error', stage='Cancelled because lecture was deleted', error=%s, lease_until=NULL, finished_at=%s, updated_at=%s WHERE lecture_id=%s AND status IN ('queued','running')", (message, now, now, str(lecture_id)))
            conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id IN (SELECT job_id FROM study_generation_jobs WHERE lecture_id=%s AND status='error')", (str(lecture_id),))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("UPDATE study_generation_jobs SET status='error', stage='Cancelled because lecture was deleted', error=?, lease_until=NULL, finished_at=?, updated_at=? WHERE lecture_id=? AND status IN ('queued','running')", (message, now, now, str(lecture_id)))
        conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id IN (SELECT job_id FROM study_generation_jobs WHERE lecture_id=? AND status='error')", (str(lecture_id),))
    finally:
        conn.close()


def get_generation_checkpoint(job_id: str, checkpoint_key: str) -> str | None:
    if postgres_enabled():
        with postgres_connection() as conn:
            row = conn.execute("SELECT content FROM study_generation_checkpoints WHERE job_id=%s AND checkpoint_key=%s", (job_id, checkpoint_key)).fetchone()
        return row["content"] if row else None
    conn = _sqlite_connection()
    try:
        row = conn.execute("SELECT content FROM study_generation_checkpoints WHERE job_id=? AND checkpoint_key=?", (job_id, checkpoint_key)).fetchone()
        return row["content"] if row else None
    finally:
        conn.close()


def save_generation_checkpoint(job_id: str, checkpoint_key: str, content: str) -> None:
    now = time.time()
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("""INSERT INTO study_generation_checkpoints(job_id, checkpoint_key, content, updated_at)
                VALUES (%s,%s,%s,%s) ON CONFLICT(job_id, checkpoint_key) DO UPDATE SET content=EXCLUDED.content, updated_at=EXCLUDED.updated_at""",
                (job_id, checkpoint_key, content, now))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("""INSERT INTO study_generation_checkpoints(job_id, checkpoint_key, content, updated_at)
            VALUES (?,?,?,?) ON CONFLICT(job_id, checkpoint_key) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at""",
            (job_id, checkpoint_key, content, now))
    finally:
        conn.close()


def delete_generation_checkpoints(job_id: str) -> None:
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id=%s", (job_id,))
        return
    conn = _sqlite_connection()
    try:
        conn.execute("DELETE FROM study_generation_checkpoints WHERE job_id=?", (job_id,))
    finally:
        conn.close()
