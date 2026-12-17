"""Phase 2 classroom resources and announcements storage.

This module is intentionally separate from the Phase 1 classroom membership
store. It creates additive tables in the authentication database and never
modifies private lecture records or vector-store data.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import auth_store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def init_classroom_content_db() -> None:
    if auth_store.postgres_enabled():
        statements = [
            """CREATE TABLE IF NOT EXISTS classroom_resources (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                faculty_user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                lecture_id TEXT NOT NULL,
                lecture_title TEXT NOT NULL,
                content_type TEXT NOT NULL DEFAULT 'lecture',
                num_chunks INTEGER NOT NULL DEFAULT 0,
                shared_at TEXT NOT NULL,
                UNIQUE(classroom_id, lecture_id)
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_announcements (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                faculty_user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_classroom_resources_lecture ON classroom_resources(lecture_id)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_resources_classroom ON classroom_resources(classroom_id, shared_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_announcements_classroom ON classroom_announcements(classroom_id, created_at DESC)",
        ]
    else:
        statements = [
            """CREATE TABLE IF NOT EXISTS classroom_resources (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                faculty_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                lecture_id TEXT NOT NULL,
                lecture_title TEXT NOT NULL,
                content_type TEXT NOT NULL DEFAULT 'lecture',
                num_chunks INTEGER NOT NULL DEFAULT 0,
                shared_at TEXT NOT NULL,
                UNIQUE(classroom_id, lecture_id)
            )""",
            """CREATE TABLE IF NOT EXISTS classroom_announcements (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                faculty_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_classroom_resources_lecture ON classroom_resources(lecture_id)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_resources_classroom ON classroom_resources(classroom_id, shared_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_classroom_announcements_classroom ON classroom_announcements(classroom_id, created_at DESC)",
        ]
    with auth_store._connection() as conn:
        for statement in statements:
            conn.execute(statement)


def add_classroom_resource(
    classroom_id: str, faculty_user_id: int, lecture: dict[str, Any]
) -> dict[str, Any]:
    title = str(lecture.get("title") or "Shared lecture").strip()[:200]
    lecture_id = str(lecture.get("id") or "").strip()
    content_type = str(lecture.get("content_type") or "lecture").strip()[:40] or "lecture"
    if not lecture_id or not title:
        raise ValueError("A valid lecture is required to share a resource.")
    resource_id = uuid.uuid4().hex
    now = _now()
    with auth_store._connection() as conn:
        try:
            conn.execute(
                """INSERT INTO classroom_resources(
                    id, classroom_id, faculty_user_id, lecture_id, lecture_title,
                    content_type, num_chunks, shared_at
                ) VALUES(?,?,?,?,?,?,?,?)""",
                (resource_id, str(classroom_id), int(faculty_user_id), lecture_id,
                 title, content_type, max(0, int(lecture.get("num_chunks") or 0)), now),
            )
        except Exception as exc:
            if getattr(exc, "sqlstate", None) == "23505" or "UNIQUE constraint failed" in str(exc):
                raise ValueError("This lecture is already shared with this classroom.") from exc
            raise
    return get_classroom_resource(classroom_id, resource_id, faculty_user_id)


def get_classroom_resource(classroom_id: str, resource_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT r.* FROM classroom_resources r
               JOIN classrooms c ON c.id=r.classroom_id
               WHERE r.classroom_id=? AND r.id=? AND r.faculty_user_id=?
                 AND c.faculty_user_id=?""",
            (str(classroom_id), str(resource_id), int(faculty_user_id), int(faculty_user_id)),
        ).fetchone()
    return _dict(row)


def list_faculty_resources(classroom_id: str, faculty_user_id: int) -> list[dict[str, Any]]:
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT r.* FROM classroom_resources r
               JOIN classrooms c ON c.id=r.classroom_id
               WHERE r.classroom_id=? AND r.faculty_user_id=? AND c.faculty_user_id=?
               ORDER BY r.shared_at DESC""",
            (str(classroom_id), int(faculty_user_id), int(faculty_user_id)),
        ).fetchall()
    return [_dict(row) for row in rows]


def list_student_classroom_resources(student_user_id: int, classroom_id: str) -> list[dict[str, Any]] | None:
    with auth_store._connection() as conn:
        membership = conn.execute(
            """SELECT 1 FROM classroom_members m JOIN classrooms c ON c.id=m.classroom_id
               WHERE m.classroom_id=? AND m.student_user_id=? AND c.is_active=TRUE""",
            (str(classroom_id), int(student_user_id)),
        ).fetchone()
        if not membership:
            return None
        rows = conn.execute(
            """SELECT r.id, r.classroom_id, r.faculty_user_id, r.lecture_id, r.lecture_title,
                      r.content_type, r.num_chunks, r.shared_at,
                      u.display_name AS faculty_name
               FROM classroom_resources r
               JOIN classrooms c ON c.id=r.classroom_id AND c.is_active=TRUE
                                      AND c.faculty_user_id=r.faculty_user_id
               JOIN classroom_members m ON m.classroom_id=c.id AND m.student_user_id=?
               JOIN users u ON u.id=r.faculty_user_id
               WHERE r.classroom_id=?
               ORDER BY r.shared_at DESC""",
            (int(student_user_id), str(classroom_id)),
        ).fetchall()
    return [_dict(row) for row in rows]


def list_student_shared_resources(student_user_id: int) -> list[dict[str, Any]]:
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT r.id, r.classroom_id, r.faculty_user_id, r.lecture_id,
                      r.lecture_title, r.content_type, r.num_chunks, r.shared_at,
                      c.name AS classroom_name
               FROM classroom_resources r
               JOIN classrooms c ON c.id=r.classroom_id AND c.is_active=TRUE
                                      AND c.faculty_user_id=r.faculty_user_id
               JOIN classroom_members m ON m.classroom_id=c.id AND m.student_user_id=?
               ORDER BY r.shared_at DESC""",
            (int(student_user_id),),
        ).fetchall()
    return [_dict(row) for row in rows]


def student_has_shared_lecture_access(
    student_user_id: int, lecture_id: str, faculty_user_id: int | None = None
) -> bool:
    params: list[Any] = [str(lecture_id), int(student_user_id)]
    owner_clause = ""
    if faculty_user_id is not None:
        owner_clause = " AND r.faculty_user_id=?"
        params.append(int(faculty_user_id))
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT 1 FROM classroom_resources r
               JOIN classrooms c ON c.id=r.classroom_id AND c.is_active=TRUE
               JOIN classroom_members m ON m.classroom_id=c.id
               WHERE r.lecture_id=? AND r.faculty_user_id=c.faculty_user_id
                 AND m.student_user_id=?""" + owner_clause + " LIMIT 1",
            tuple(params),
        ).fetchone()
    return row is not None


def remove_classroom_resource(classroom_id: str, resource_id: str, faculty_user_id: int) -> bool:
    with auth_store._connection() as conn:
        cur = conn.execute(
            """DELETE FROM classroom_resources
               WHERE id=? AND classroom_id=? AND faculty_user_id=?
                 AND EXISTS (SELECT 1 FROM classrooms c WHERE c.id=classroom_resources.classroom_id AND c.faculty_user_id=?)""",
            (str(resource_id), str(classroom_id), int(faculty_user_id), int(faculty_user_id)),
        )
        return cur.rowcount > 0


def remove_resources_for_lecture(lecture_id: str, faculty_user_id: int | None = None) -> int:
    try:
        with auth_store._connection() as conn:
            if faculty_user_id is None:
                cur = conn.execute("DELETE FROM classroom_resources WHERE lecture_id=?", (str(lecture_id),))
            else:
                cur = conn.execute(
                    "DELETE FROM classroom_resources WHERE lecture_id=? AND faculty_user_id=?",
                    (str(lecture_id), int(faculty_user_id)),
                )
            return cur.rowcount
    except Exception as exc:
        # Older or isolated test databases may not have run the additive
        # Phase 2 migration yet. In that case no classroom resource rows can
        # exist, so deletion of the original lecture must remain unaffected.
        message = str(exc).lower()
        if getattr(exc, "sqlstate", None) == "42P01" or "no such table: classroom_resources" in message or 'relation "classroom_resources" does not exist' in message:
            return 0
        raise


def create_announcement(
    classroom_id: str, faculty_user_id: int, title: str, body: str, is_pinned: bool = False
) -> dict[str, Any]:
    title = str(title or "").strip()
    body = str(body or "").strip()
    if not title or len(title) > 120:
        raise ValueError("Announcement title must be between 1 and 120 characters.")
    if not body or len(body) > 5000:
        raise ValueError("Announcement message must be between 1 and 5,000 characters.")
    announcement_id = uuid.uuid4().hex
    now = _now()
    with auth_store._connection() as conn:
        conn.execute(
            """INSERT INTO classroom_announcements(
                id, classroom_id, faculty_user_id, title, body, is_pinned, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (announcement_id, str(classroom_id), int(faculty_user_id), title, body, bool(is_pinned), now, now),
        )
    return get_faculty_announcement(classroom_id, announcement_id, faculty_user_id)


def get_faculty_announcement(classroom_id: str, announcement_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT a.* FROM classroom_announcements a
               JOIN classrooms c ON c.id=a.classroom_id
               WHERE a.classroom_id=? AND a.id=? AND a.faculty_user_id=? AND c.faculty_user_id=?""",
            (str(classroom_id), str(announcement_id), int(faculty_user_id), int(faculty_user_id)),
        ).fetchone()
    return _dict(row)


def list_faculty_announcements(classroom_id: str, faculty_user_id: int) -> list[dict[str, Any]]:
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT a.* FROM classroom_announcements a
               JOIN classrooms c ON c.id=a.classroom_id
               WHERE a.classroom_id=? AND a.faculty_user_id=? AND c.faculty_user_id=?
               ORDER BY a.is_pinned DESC, a.created_at DESC""",
            (str(classroom_id), int(faculty_user_id), int(faculty_user_id)),
        ).fetchall()
    return [_dict(row) for row in rows]


def list_student_announcements(student_user_id: int, classroom_id: str) -> list[dict[str, Any]] | None:
    with auth_store._connection() as conn:
        membership = conn.execute(
            """SELECT 1 FROM classroom_members m JOIN classrooms c ON c.id=m.classroom_id
               WHERE m.classroom_id=? AND m.student_user_id=? AND c.is_active=TRUE""",
            (str(classroom_id), int(student_user_id)),
        ).fetchone()
        if not membership:
            return None
        rows = conn.execute(
            """SELECT a.id, a.classroom_id, a.title, a.body, a.is_pinned,
                      a.created_at, a.updated_at, u.display_name AS faculty_name
               FROM classroom_announcements a
               JOIN classrooms c ON c.id=a.classroom_id AND c.is_active=TRUE
               JOIN classroom_members m ON m.classroom_id=c.id AND m.student_user_id=?
               JOIN users u ON u.id=a.faculty_user_id
               WHERE a.classroom_id=?
               ORDER BY a.is_pinned DESC, a.created_at DESC""",
            (int(student_user_id), str(classroom_id)),
        ).fetchall()
    return [_dict(row) for row in rows]


def update_announcement(
    classroom_id: str, announcement_id: str, faculty_user_id: int,
    title: str, body: str, is_pinned: bool = False,
) -> dict[str, Any] | None:
    title = str(title or "").strip()
    body = str(body or "").strip()
    if not title or len(title) > 120:
        raise ValueError("Announcement title must be between 1 and 120 characters.")
    if not body or len(body) > 5000:
        raise ValueError("Announcement message must be between 1 and 5,000 characters.")
    with auth_store._connection() as conn:
        cur = conn.execute(
            """UPDATE classroom_announcements SET title=?, body=?, is_pinned=?, updated_at=?
               WHERE id=? AND classroom_id=? AND faculty_user_id=?
                 AND EXISTS (SELECT 1 FROM classrooms c WHERE c.id=classroom_announcements.classroom_id AND c.faculty_user_id=?)""",
            (title, body, bool(is_pinned), _now(), str(announcement_id), str(classroom_id),
             int(faculty_user_id), int(faculty_user_id)),
        )
        if cur.rowcount <= 0:
            return None
    return get_faculty_announcement(classroom_id, announcement_id, faculty_user_id)


def delete_announcement(classroom_id: str, announcement_id: str, faculty_user_id: int) -> bool:
    with auth_store._connection() as conn:
        cur = conn.execute(
            """DELETE FROM classroom_announcements
               WHERE id=? AND classroom_id=? AND faculty_user_id=?
                 AND EXISTS (SELECT 1 FROM classrooms c WHERE c.id=classroom_announcements.classroom_id AND c.faculty_user_id=?)""",
            (str(announcement_id), str(classroom_id), int(faculty_user_id), int(faculty_user_id)),
        )
        return cur.rowcount > 0
