"""Persistent cache for generated lecture summaries and detailed notes."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from storage.database import postgres_connection, postgres_enabled


def documents_fingerprint(docs) -> str:
    digest = hashlib.sha256()
    for doc in docs:
        metadata = json.dumps(doc.metadata or {}, sort_keys=True, ensure_ascii=False, default=str)
        for value in (metadata, doc.page_content or ""):
            encoded = value.encode("utf-8")
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
    return digest.hexdigest()


def _sqlite_connection():
    path = os.getenv("STUDY_CONTENT_DB_PATH", "study_content.sqlite3")
    Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("""CREATE TABLE IF NOT EXISTS generated_content (
        lecture_id TEXT NOT NULL,
        content_kind TEXT NOT NULL,
        source_hash TEXT NOT NULL,
        content TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (lecture_id, content_kind)
    )""")
    return conn


def get_generated_content(lecture_id: str, content_kind: str, source_hash: str) -> str | None:
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS study_generated_content (
                lecture_id TEXT NOT NULL,
                content_kind TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (lecture_id, content_kind)
            )""")
            row = conn.execute(
                "SELECT source_hash, content FROM study_generated_content WHERE lecture_id = %s AND content_kind = %s",
                (str(lecture_id), content_kind),
            ).fetchone()
        if row and row["source_hash"] == source_hash:
            return row["content"]
        return None

    conn = _sqlite_connection()
    try:
        row = conn.execute(
            "SELECT source_hash, content FROM generated_content WHERE lecture_id = ? AND content_kind = ?",
            (str(lecture_id), content_kind),
        ).fetchone()
        return row["content"] if row and row["source_hash"] == source_hash else None
    finally:
        conn.close()


def save_generated_content(lecture_id: str, content_kind: str, source_hash: str, content: str) -> None:
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS study_generated_content (
                lecture_id TEXT NOT NULL,
                content_kind TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (lecture_id, content_kind)
            )""")
            conn.execute("""INSERT INTO study_generated_content
                (lecture_id, content_kind, source_hash, content, updated_at)
                VALUES (%s, %s, %s, %s, NOW())
                ON CONFLICT (lecture_id, content_kind) DO UPDATE SET
                    source_hash = EXCLUDED.source_hash,
                    content = EXCLUDED.content,
                    updated_at = NOW()""",
                (str(lecture_id), content_kind, source_hash, content),
            )
        return

    conn = _sqlite_connection()
    try:
        conn.execute("""INSERT INTO generated_content
            (lecture_id, content_kind, source_hash, content, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(lecture_id, content_kind) DO UPDATE SET
                source_hash = excluded.source_hash,
                content = excluded.content,
                updated_at = excluded.updated_at""",
            (str(lecture_id), content_kind, source_hash, content,
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()


def delete_generated_content(lecture_id: str) -> None:
    if postgres_enabled():
        with postgres_connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS study_generated_content (
                lecture_id TEXT NOT NULL,
                content_kind TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (lecture_id, content_kind)
            )""")
            conn.execute(
                "DELETE FROM study_generated_content WHERE lecture_id = %s",
                (str(lecture_id),),
            )
        return

    conn = _sqlite_connection()
    try:
        conn.execute("DELETE FROM generated_content WHERE lecture_id = ?", (str(lecture_id),))
        conn.commit()
    finally:
        conn.close()
