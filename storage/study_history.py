"""Durable, user-scoped history for generated study materials and RAG chats.

This module is additive: it stores per-user copies of summaries/notes and chat
turns in the existing auth database. It does not modify lecture indexes,
ChromaDB, generation jobs, or existing generated-content caches.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

import auth_store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load_json(value: str | None, fallback):
    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def _dict(row):
    return dict(row) if row is not None else None


def init_study_history_db() -> None:
    """Create durable study-material and chat-history tables idempotently."""
    user_id_type = "BIGINT" if auth_store.postgres_enabled() else "INTEGER"
    statements = [
        f"""CREATE TABLE IF NOT EXISTS saved_study_materials (
            id TEXT PRIMARY KEY,
            user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lecture_id TEXT NOT NULL,
            lecture_title TEXT NOT NULL DEFAULT '',
            material_type TEXT NOT NULL CHECK(material_type IN ('summary','detailed_notes')),
            source_hash TEXT NOT NULL DEFAULT '',
            content_hash TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, lecture_id, material_type, source_hash, content_hash)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_saved_materials_user_lecture ON saved_study_materials(user_id, lecture_id, material_type, created_at DESC)",
        f"""CREATE TABLE IF NOT EXISTS study_chat_conversations (
            user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lecture_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            lecture_title TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(user_id, lecture_id, session_id)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_study_chat_conversations_recent ON study_chat_conversations(user_id, lecture_id, updated_at DESC)",
        f"""CREATE TABLE IF NOT EXISTS study_chat_turns (
            id TEXT PRIMARY KEY,
            user_id {user_id_type} NOT NULL,
            lecture_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            sources_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            UNIQUE(user_id, lecture_id, session_id, turn_id),
            FOREIGN KEY(user_id, lecture_id, session_id)
                REFERENCES study_chat_conversations(user_id, lecture_id, session_id) ON DELETE CASCADE
        )""",
        "CREATE INDEX IF NOT EXISTS idx_study_chat_turns_order ON study_chat_turns(user_id, lecture_id, session_id, created_at)",
    ]
    with auth_store._connection() as conn:
        for statement in statements:
            conn.execute(statement)


def save_study_material(
    user_id: int,
    lecture_id: str,
    lecture_title: str,
    material_type: str,
    source_hash: str,
    content: str,
) -> dict[str, Any]:
    """Save a durable per-user snapshot; repeat saves of identical output dedupe."""
    kind = str(material_type or "").strip().lower()
    if kind not in {"summary", "detailed_notes"}:
        raise ValueError("Unsupported saved study material type.")
    text = str(content or "").strip()
    if not text:
        raise ValueError("Saved study material cannot be empty.")
    source = str(source_hash or "")[:128]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    material_id = uuid.uuid4().hex
    created_at = _now()
    with auth_store._connection() as conn:
        conn.execute(
            """INSERT INTO saved_study_materials(
                id, user_id, lecture_id, lecture_title, material_type,
                source_hash, content_hash, content, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(user_id, lecture_id, material_type, source_hash, content_hash) DO NOTHING""",
            (material_id, int(user_id), str(lecture_id), str(lecture_title or "")[:240],
             kind, source, digest, text, created_at),
        )
        row = conn.execute(
            """SELECT id, user_id, lecture_id, lecture_title, material_type,
                      source_hash, content_hash, created_at
               FROM saved_study_materials
               WHERE user_id=? AND lecture_id=? AND material_type=?
                 AND source_hash=? AND content_hash=?""",
            (int(user_id), str(lecture_id), kind, source, digest),
        ).fetchone()
    return _dict(row) or {}


def list_study_materials(
    user_id: int, lecture_id: str, material_type: str, *, current_source_hash: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    kind = str(material_type or "").strip().lower()
    if kind not in {"summary", "detailed_notes"}:
        raise ValueError("Unsupported saved study material type.")
    limit = max(1, min(100, int(limit)))
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT id, lecture_id, lecture_title, material_type, source_hash,
                      content_hash, created_at, LENGTH(content) AS content_chars
               FROM saved_study_materials
               WHERE user_id=? AND lecture_id=? AND material_type=?
               ORDER BY created_at DESC LIMIT ?""",
            (int(user_id), str(lecture_id), kind, limit),
        ).fetchall()
    items = [_dict(row) for row in rows]
    for item in items:
        item["is_current"] = (
            current_source_hash is not None
            and str(item.get("source_hash") or "") == str(current_source_hash)
        )
    return items


def get_study_material(user_id: int, lecture_id: str, material_id: str) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT id, lecture_id, lecture_title, material_type, source_hash,
                      content_hash, content, created_at
               FROM saved_study_materials
               WHERE id=? AND user_id=? AND lecture_id=?""",
            (str(material_id), int(user_id), str(lecture_id)),
        ).fetchone()
    return _dict(row)


def save_chat_turn(
    user_id: int,
    lecture_id: str,
    lecture_title: str,
    session_id: str,
    turn_id: str,
    question: str,
    answer: str,
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Persist one complete chat exchange and update its conversation index."""
    uid = int(user_id)
    lecture = str(lecture_id)
    session = str(session_id or "").strip()
    turn = str(turn_id or "").strip() or uuid.uuid4().hex
    prompt = str(question or "").strip()
    reply = str(answer or "").strip()
    if not session or len(session) > 64 or not prompt or not reply:
        raise ValueError("A complete chat turn is required.")
    source_payload = sources if isinstance(sources, list) else []
    created_at = _now()
    with auth_store._connection() as conn:
        existing = conn.execute(
            """SELECT turn_id, created_at FROM study_chat_turns
               WHERE user_id=? AND lecture_id=? AND session_id=? AND turn_id=?""",
            (uid, lecture, session, turn),
        ).fetchone()
        if existing:
            return _dict(existing) or {}
        conversation = conn.execute(
            """SELECT title FROM study_chat_conversations
               WHERE user_id=? AND lecture_id=? AND session_id=?""",
            (uid, lecture, session),
        ).fetchone()
        title = prompt[:100]
        conn.execute(
            """INSERT INTO study_chat_conversations(
                user_id, lecture_id, session_id, lecture_title, title, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(user_id, lecture_id, session_id) DO UPDATE SET
                lecture_title=CASE WHEN excluded.lecture_title<>'' THEN excluded.lecture_title ELSE study_chat_conversations.lecture_title END,
                title=CASE WHEN study_chat_conversations.title='' THEN excluded.title ELSE study_chat_conversations.title END,
                updated_at=excluded.updated_at""",
            (uid, lecture, session, str(lecture_title or "")[:240], title, created_at, created_at),
        )
        conn.execute(
            """INSERT INTO study_chat_turns(
                id, user_id, lecture_id, session_id, turn_id, question, answer, sources_json, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id, lecture_id, session_id, turn_id) DO NOTHING""",
            (uuid.uuid4().hex, uid, lecture, session, turn, prompt[:2000], reply,
             _json(source_payload), created_at),
        )
        conn.execute(
            """UPDATE study_chat_conversations SET updated_at=?
               WHERE user_id=? AND lecture_id=? AND session_id=?""",
            (created_at, uid, lecture, session),
        )
        row = conn.execute(
            """SELECT turn_id, created_at FROM study_chat_turns
               WHERE user_id=? AND lecture_id=? AND session_id=? AND turn_id=?""",
            (uid, lecture, session, turn),
        ).fetchone()
    return _dict(row) or {}


def list_chat_conversations(user_id: int, lecture_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(100, int(limit)))
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT c.session_id, c.lecture_id, c.lecture_title, c.title,
                      c.created_at, c.updated_at,
                      (COUNT(t.id) * 2) AS message_count
               FROM study_chat_conversations c
               LEFT JOIN study_chat_turns t
                 ON t.user_id=c.user_id AND t.lecture_id=c.lecture_id AND t.session_id=c.session_id
               WHERE c.user_id=? AND c.lecture_id=?
               GROUP BY c.user_id, c.lecture_id, c.session_id, c.lecture_title,
                        c.title, c.created_at, c.updated_at
               ORDER BY c.updated_at DESC LIMIT ?""",
            (int(user_id), str(lecture_id), limit),
        ).fetchall()
    return [_dict(row) for row in rows]


def list_chat_turns(
    user_id: int, lecture_id: str, session_id: str, *, limit: int = 100,
) -> list[dict[str, Any]]:
    limit = max(1, min(500, int(limit)))
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT t.turn_id, t.question, t.answer, t.sources_json, t.created_at
               FROM study_chat_turns t
               JOIN study_chat_conversations c
                 ON c.user_id=t.user_id AND c.lecture_id=t.lecture_id AND c.session_id=t.session_id
               WHERE t.user_id=? AND t.lecture_id=? AND t.session_id=?
               ORDER BY t.created_at DESC, t.id DESC LIMIT ?""",
            (int(user_id), str(lecture_id), str(session_id), limit),
        ).fetchall()
    items = []
    for row in reversed(rows):
        item = _dict(row) or {}
        item["sources"] = _load_json(item.pop("sources_json", None), [])
        items.append(item)
    return items


def conversation_exists(user_id: int, lecture_id: str, session_id: str) -> bool:
    with auth_store._connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM study_chat_conversations WHERE user_id=? AND lecture_id=? AND session_id=?",
            (int(user_id), str(lecture_id), str(session_id)),
        ).fetchone()
    return row is not None
