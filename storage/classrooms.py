"""Classroom, invitation-code, and enrollment storage.

This module deliberately uses the authentication database so classroom
membership and users share the same database backend and foreign-key domain.
It adds new tables only; it does not alter user, session, lecture, or RAG data.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import auth_store

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_RE = re.compile(r"^[A-Z2-9]{8,20}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise_code(code: str) -> str:
    return re.sub(r"[-\s]", "", str(code or "")).upper()


def _code_hash(code: str) -> str:
    return hashlib.sha256(_normalise_code(code).encode("ascii")).hexdigest()


def _row_dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def init_classroom_db() -> None:
    """Create Phase 1 tables idempotently in the configured auth database."""
    if auth_store.postgres_enabled():
        statements = [
            """CREATE TABLE IF NOT EXISTS classrooms (
                id TEXT PRIMARY KEY,
                faculty_user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                subject TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT '',
                semester TEXT NOT NULL DEFAULT '',
                academic_year TEXT NOT NULL DEFAULT '',
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_members (
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                student_user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                joined_at TEXT NOT NULL,
                PRIMARY KEY(classroom_id, student_user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_invites (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                code_hash TEXT NOT NULL UNIQUE,
                max_uses INTEGER,
                uses_count INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT,
                revoked_at TEXT,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_classrooms_faculty ON classrooms(faculty_user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_members_student ON classroom_members(student_user_id, joined_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_invites_classroom ON classroom_invites(classroom_id, created_at DESC)",
        ]
    else:
        statements = [
            """CREATE TABLE IF NOT EXISTS classrooms (
                id TEXT PRIMARY KEY,
                faculty_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                subject TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT '',
                semester TEXT NOT NULL DEFAULT '',
                academic_year TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_members (
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                student_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                joined_at TEXT NOT NULL,
                PRIMARY KEY(classroom_id, student_user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_invites (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                code_hash TEXT NOT NULL UNIQUE,
                max_uses INTEGER,
                uses_count INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT,
                revoked_at TEXT,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_classrooms_faculty ON classrooms(faculty_user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_members_student ON classroom_members(student_user_id, joined_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_invites_classroom ON classroom_invites(classroom_id, created_at DESC)",
        ]
    with auth_store._connection() as conn:
        for statement in statements:
            conn.execute(statement)


def create_classroom(faculty_user_id: int, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    subject = str(data.get("subject") or "").strip()
    department = str(data.get("department") or "").strip()
    semester = str(data.get("semester") or "").strip()
    academic_year = str(data.get("academic_year") or "").strip()
    if not name or len(name) > 100:
        raise ValueError("Classroom name must be between 1 and 100 characters.")
    if not subject or len(subject) > 100:
        raise ValueError("Subject must be between 1 and 100 characters.")
    if len(department) > 100 or len(semester) > 30 or len(academic_year) > 30:
        raise ValueError("Department, semester, or academic year is too long.")

    classroom_id = uuid.uuid4().hex
    now = _now()
    with auth_store._connection() as conn:
        conn.execute(
            """INSERT INTO classrooms(
                id, faculty_user_id, name, subject, department, semester,
                academic_year, is_active, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (classroom_id, int(faculty_user_id), name, subject, department,
             semester, academic_year, True, now, now),
        )
    return get_faculty_classroom(classroom_id, faculty_user_id)


def list_faculty_classrooms(faculty_user_id: int) -> list[dict[str, Any]]:
    now = _now()
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT c.*,
                      (SELECT COUNT(*) FROM classroom_members m WHERE m.classroom_id=c.id) AS student_count,
                      (SELECT COUNT(*) FROM classroom_invites i
                       WHERE i.classroom_id=c.id AND i.revoked_at IS NULL
                         AND (i.expires_at IS NULL OR i.expires_at > ?)
                         AND (i.max_uses IS NULL OR i.uses_count < i.max_uses)) AS active_invite_count
               FROM classrooms c
               WHERE c.faculty_user_id=?
               ORDER BY c.created_at DESC""",
            (now, int(faculty_user_id)),
        ).fetchall()
    return [_row_dict(row) for row in rows]


def list_student_classrooms(student_user_id: int) -> list[dict[str, Any]]:
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT c.id, c.name, c.subject, c.department, c.semester,
                      c.academic_year, c.created_at, m.joined_at,
                      u.display_name AS faculty_name
               FROM classroom_members m
               JOIN classrooms c ON c.id=m.classroom_id AND c.is_active=TRUE
               JOIN users u ON u.id=c.faculty_user_id
               WHERE m.student_user_id=?
               ORDER BY m.joined_at DESC""",
            (int(student_user_id),),
        ).fetchall()
    return [_row_dict(row) for row in rows]


def get_faculty_classroom(classroom_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT c.*,
                      (SELECT COUNT(*) FROM classroom_members m WHERE m.classroom_id=c.id) AS student_count
               FROM classrooms c WHERE c.id=? AND c.faculty_user_id=?""",
            (str(classroom_id), int(faculty_user_id)),
        ).fetchone()
    return _row_dict(row)


def get_faculty_classroom_detail(classroom_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    classroom = get_faculty_classroom(classroom_id, faculty_user_id)
    if not classroom:
        return None
    now = _now()
    with auth_store._connection() as conn:
        students = conn.execute(
            """SELECT u.id, u.display_name, u.email, m.joined_at
               FROM classroom_members m
               JOIN users u ON u.id=m.student_user_id
               WHERE m.classroom_id=?
               ORDER BY u.display_name COLLATE NOCASE, u.email COLLATE NOCASE""",
            (str(classroom_id),),
        ).fetchall()
        invites = conn.execute(
            """SELECT id, max_uses, uses_count, expires_at, revoked_at, created_at,
                      CASE WHEN revoked_at IS NOT NULL THEN 'revoked'
                           WHEN expires_at IS NOT NULL AND expires_at <= ? THEN 'expired'
                           WHEN max_uses IS NOT NULL AND uses_count >= max_uses THEN 'used_up'
                           ELSE 'active' END AS status
               FROM classroom_invites WHERE classroom_id=?
               ORDER BY created_at DESC""",
            (now, str(classroom_id)),
        ).fetchall()
    classroom["students"] = [_row_dict(row) for row in students]
    classroom["invites"] = [_row_dict(row) for row in invites]
    return classroom


def validate_invite_code(code: str) -> dict[str, Any]:
    normalized = _normalise_code(code)
    if not _CODE_RE.fullmatch(normalized):
        raise ValueError("Enter a valid classroom invitation code.")
    now = _now()
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT i.id AS invite_id, i.classroom_id, i.max_uses, i.uses_count,
                      i.expires_at, i.revoked_at, c.name AS classroom_name, c.is_active
               FROM classroom_invites i
               JOIN classrooms c ON c.id=i.classroom_id
               WHERE i.code_hash=?""",
            (_code_hash(normalized),),
        ).fetchone()
    invite = _row_dict(row)
    if not invite or not invite["is_active"]:
        raise ValueError("This classroom invitation code is invalid or unavailable.")
    if invite["revoked_at"]:
        raise ValueError("This classroom invitation code has been revoked.")
    if invite["expires_at"] and invite["expires_at"] <= now:
        raise ValueError("This classroom invitation code has expired.")
    if invite["max_uses"] is not None and int(invite["uses_count"]) >= int(invite["max_uses"]):
        raise ValueError("This classroom invitation code has reached its usage limit.")
    return invite


def create_invite(
    classroom_id: str,
    faculty_user_id: int,
    expires_in_days: int = 30,
    max_uses: int | None = 100,
) -> dict[str, Any] | None:
    if not get_faculty_classroom(classroom_id, faculty_user_id):
        return None
    if not 1 <= int(expires_in_days) <= 365:
        raise ValueError("Invitation expiration must be between 1 and 365 days.")
    if max_uses is not None and not 1 <= int(max_uses) <= 5000:
        raise ValueError("Maximum uses must be between 1 and 5000, or unlimited.")

    for _ in range(5):
        raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))
        code = f"CSD-{raw[:5]}-{raw[5:]}"
        invite_id = uuid.uuid4().hex
        now_dt = datetime.now(timezone.utc)
        expires_at = (now_dt + timedelta(days=int(expires_in_days))).isoformat(timespec="seconds")
        try:
            with auth_store._connection() as conn:
                conn.execute(
                    """INSERT INTO classroom_invites(
                        id, classroom_id, code_hash, max_uses, uses_count,
                        expires_at, revoked_at, created_at
                    ) VALUES(?,?,?,?,?,?,?,?)""",
                    (invite_id, str(classroom_id), _code_hash(code), max_uses, 0,
                     expires_at, None, now_dt.isoformat(timespec="seconds")),
                )
            return {
                "id": invite_id,
                "code": code,
                "max_uses": max_uses,
                "uses_count": 0,
                "expires_at": expires_at,
                "created_at": now_dt.isoformat(timespec="seconds"),
                "status": "active",
            }
        except Exception as exc:
            is_unique_conflict = isinstance(exc, sqlite3.IntegrityError) or getattr(exc, "sqlstate", None) == "23505"
            if not is_unique_conflict:
                raise
    raise RuntimeError("Could not create a unique invitation code. Please try again.")


def join_classroom_by_code(student_user_id: int, code: str) -> dict[str, Any]:
    normalized = _normalise_code(code)
    if not _CODE_RE.fullmatch(normalized):
        raise ValueError("Enter a valid classroom invitation code.")
    now = _now()
    with auth_store._connection() as conn:
        if not auth_store.postgres_enabled():
            conn.connection.execute("BEGIN IMMEDIATE")
        lock_suffix = " FOR UPDATE OF i" if auth_store.postgres_enabled() else ""
        row = conn.execute(
            """SELECT i.id AS invite_id, i.classroom_id, i.max_uses, i.uses_count,
                      i.expires_at, i.revoked_at, c.name AS classroom_name, c.is_active
               FROM classroom_invites i
               JOIN classrooms c ON c.id=i.classroom_id
               WHERE i.code_hash=?""" + lock_suffix,
            (_code_hash(normalized),),
        ).fetchone()
        invite = _row_dict(row)
        if not invite or not invite["is_active"]:
            raise ValueError("This classroom invitation code is invalid or unavailable.")

        existing = conn.execute(
            "SELECT 1 FROM classroom_members WHERE classroom_id=? AND student_user_id=?",
            (invite["classroom_id"], int(student_user_id)),
        ).fetchone()
        if existing:
            return {"classroom_id": invite["classroom_id"], "classroom_name": invite["classroom_name"], "already_member": True}

        if invite["revoked_at"]:
            raise ValueError("This classroom invitation code has been revoked.")
        if invite["expires_at"] and invite["expires_at"] <= now:
            raise ValueError("This classroom invitation code has expired.")
        if invite["max_uses"] is not None and int(invite["uses_count"]) >= int(invite["max_uses"]):
            raise ValueError("This classroom invitation code has reached its usage limit.")

        inserted = conn.execute(
            """INSERT INTO classroom_members(classroom_id, student_user_id, joined_at)
               VALUES(?,?,?) ON CONFLICT(classroom_id, student_user_id) DO NOTHING""",
            (invite["classroom_id"], int(student_user_id), now),
        )
        if inserted.rowcount == 0:
            return {"classroom_id": invite["classroom_id"], "classroom_name": invite["classroom_name"], "already_member": True}

        updated = conn.execute(
            """UPDATE classroom_invites SET uses_count=uses_count+1
               WHERE id=? AND revoked_at IS NULL
                 AND (expires_at IS NULL OR expires_at > ?)
                 AND (max_uses IS NULL OR uses_count < max_uses)""",
            (invite["invite_id"], now),
        )
        if updated.rowcount != 1:
            raise ValueError("This classroom invitation code is no longer available.")

    return {"classroom_id": invite["classroom_id"], "classroom_name": invite["classroom_name"], "already_member": False}


def revoke_invite(classroom_id: str, invite_id: str, faculty_user_id: int) -> bool:
    if not get_faculty_classroom(classroom_id, faculty_user_id):
        return False
    with auth_store._connection() as conn:
        result = conn.execute(
            """UPDATE classroom_invites SET revoked_at=?
               WHERE id=? AND classroom_id=? AND revoked_at IS NULL""",
            (_now(), str(invite_id), str(classroom_id)),
        )
    return result.rowcount > 0


def remove_student(classroom_id: str, student_user_id: int, faculty_user_id: int) -> bool:
    if not get_faculty_classroom(classroom_id, faculty_user_id):
        return False
    with auth_store._connection() as conn:
        result = conn.execute(
            """DELETE FROM classroom_members
               WHERE classroom_id=? AND student_user_id=?""",
            (str(classroom_id), int(student_user_id)),
        )
    return result.rowcount > 0


def is_classroom_member(classroom_id: str, student_user_id: int) -> bool:
    with auth_store._connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM classroom_members WHERE classroom_id=? AND student_user_id=?",
            (str(classroom_id), int(student_user_id)),
        ).fetchone()
    return row is not None
