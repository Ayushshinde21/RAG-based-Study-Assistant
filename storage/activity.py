"""Phase 3 student activity and quiz-attempt storage.

All records live in the authentication database so student, classroom, and
faculty ownership checks share one transaction domain. The module is additive:
it creates new tables and never changes existing lecture or RAG records.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import auth_store

_TRACKED_EVENTS = {
    "lecture_opened",
    "summary_accessed",
    "detailed_notes_accessed",
    "quiz_generated",
    "quiz_attempted",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _as_dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load_json(value: str | None, fallback):
    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def init_activity_db() -> None:
    """Create Phase 3 activity, quiz-session, and attempt tables idempotently."""
    user_id_type = "BIGINT" if auth_store.postgres_enabled() else "INTEGER"
    statements = [
        f"""CREATE TABLE IF NOT EXISTS student_activity_events (
            id TEXT PRIMARY KEY,
            student_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
            lecture_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            event_key TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{{}}',
            occurred_at TEXT NOT NULL,
            UNIQUE(student_user_id, classroom_id, event_key)
        )""",
        f"""CREATE TABLE IF NOT EXISTS student_quiz_sessions (
            id TEXT PRIMARY KEY,
            generation_job_id TEXT NOT NULL UNIQUE,
            student_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lecture_id TEXT NOT NULL,
            questions_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            source_hash TEXT NOT NULL DEFAULT '',
            question_count INTEGER NOT NULL DEFAULT 0
        )""",
        f"""CREATE TABLE IF NOT EXISTS student_quiz_attempts (
            id TEXT PRIMARY KEY,
            student_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            classroom_id TEXT REFERENCES classrooms(id) ON DELETE SET NULL,
            classroom_scope TEXT NOT NULL DEFAULT '',
            lecture_id TEXT NOT NULL,
            lecture_title TEXT NOT NULL DEFAULT '',
            quiz_session_id TEXT NOT NULL REFERENCES student_quiz_sessions(id) ON DELETE CASCADE,
            submission_id TEXT NOT NULL,
            question_count INTEGER NOT NULL,
            score INTEGER NOT NULL,
            percentage DOUBLE PRECISION NOT NULL,
            answers_json TEXT NOT NULL,
            result_json TEXT NOT NULL,
            attempted_at TEXT NOT NULL,
            UNIQUE(student_user_id, classroom_scope, submission_id)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_student_activity_classroom_time ON student_activity_events(classroom_id, occurred_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_student_activity_student_time ON student_activity_events(student_user_id, occurred_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_quiz_attempts_classroom_time ON student_quiz_attempts(classroom_id, attempted_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_quiz_attempts_student_time ON student_quiz_attempts(student_user_id, attempted_at DESC)",
    ]
    with auth_store._connection() as conn:
        for statement in statements:
            conn.execute(statement)
        if auth_store.postgres_enabled():
            columns = {str(row["column_name"]) for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='student_quiz_sessions'"
            ).fetchall()}
        else:
            columns = {str(row["name"]) for row in conn.execute(
                "PRAGMA table_info(student_quiz_sessions)"
            ).fetchall()}
        if "source_hash" not in columns:
            suffix = " IF NOT EXISTS" if auth_store.postgres_enabled() else ""
            conn.execute(f"ALTER TABLE student_quiz_sessions ADD COLUMN{suffix} source_hash TEXT NOT NULL DEFAULT ''")
        if "question_count" not in columns:
            suffix = " IF NOT EXISTS" if auth_store.postgres_enabled() else ""
            conn.execute(f"ALTER TABLE student_quiz_sessions ADD COLUMN{suffix} question_count INTEGER NOT NULL DEFAULT 0")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_quiz_sessions_history ON student_quiz_sessions(student_user_id, lecture_id, source_hash, question_count, created_at DESC)")


def _classrooms_for_student_lecture(conn, student_user_id: int, lecture_id: str) -> list[str]:
    rows = conn.execute(
        """SELECT DISTINCT c.id
           FROM classroom_resources r
           JOIN classrooms c ON c.id=r.classroom_id AND c.is_active=TRUE
                                  AND c.faculty_user_id=r.faculty_user_id
           JOIN classroom_members m ON m.classroom_id=c.id
           WHERE r.lecture_id=? AND m.student_user_id=?
           ORDER BY c.id""",
        (str(lecture_id), int(student_user_id)),
    ).fetchall()
    return [str(row["id"]) for row in rows]


def record_activity(
    student_user_id: int,
    lecture_id: str,
    event_type: str,
    *,
    event_key: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> int:
    """Record one event in every active classroom currently sharing the lecture.

    Private student lectures do not create faculty-visible classroom events.
    The optional event key makes polling/retries idempotent per classroom.
    """
    event_type = str(event_type or "").strip()
    if event_type not in _TRACKED_EVENTS:
        raise ValueError("Unsupported activity event type.")
    now = _now()
    key = (str(event_key or "").strip() or uuid.uuid4().hex)[:120]
    safe_metadata = metadata if isinstance(metadata, dict) else {}
    metadata_json = _json(safe_metadata)
    inserted = 0
    with auth_store._connection() as conn:
        classroom_ids = _classrooms_for_student_lecture(conn, student_user_id, lecture_id)
        for classroom_id in classroom_ids:
            cur = conn.execute(
                """INSERT INTO student_activity_events(
                    id, student_user_id, classroom_id, lecture_id, event_type,
                    event_key, metadata_json, occurred_at
                ) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(student_user_id, classroom_id, event_key) DO NOTHING""",
                (uuid.uuid4().hex, int(student_user_id), classroom_id, str(lecture_id),
                 event_type, key, metadata_json, now),
            )
            inserted += max(0, int(cur.rowcount or 0))
    return inserted


def create_or_get_quiz_session(
    generation_job_id: str,
    student_user_id: int,
    lecture_id: str,
    questions: list[dict[str, Any]],
    *,
    source_hash: str = "",
    refresh: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Persist answer keys server-side and reuse the user's current quiz when appropriate."""
    if not isinstance(questions, list) or not 1 <= len(questions) <= 10:
        raise ValueError("The generated quiz is invalid.")
    validated: list[dict[str, Any]] = []
    for item in questions:
        if not isinstance(item, dict):
            raise ValueError("The generated quiz contains an invalid question.")
        answer = str(item.get("answer") or "").upper()
        options = item.get("options")
        if (not str(item.get("question") or "").strip()
                or answer not in {"A", "B", "C", "D"}
                or not isinstance(options, dict)
                or set(options) != {"A", "B", "C", "D"}):
            raise ValueError("The generated quiz is missing a valid answer key.")
        validated.append({
            "question": str(item["question"]).strip()[:2000],
            "options": {key: str(options[key])[:1000] for key in ("A", "B", "C", "D")},
            "answer": answer,
            "explanation": str(item.get("explanation") or "")[:3000],
            # Optional topic metadata supports Phase 5 learning analytics. Older
            # cached quizzes remain valid and are classified on demand.
            "topic": str(item.get("topic") or "").strip()[:100],
        })

    session_id = uuid.uuid4().hex
    created_at = _now()
    source_hash = str(source_hash or "")[:128]
    with auth_store._connection() as conn:
        existing = conn.execute(
            "SELECT * FROM student_quiz_sessions WHERE generation_job_id=? AND student_user_id=?",
            (str(generation_job_id), int(student_user_id)),
        ).fetchone()
        if existing:
            return _as_dict(existing), False
        if source_hash and not refresh:
            reusable = conn.execute(
                """SELECT * FROM student_quiz_sessions
                   WHERE student_user_id=? AND lecture_id=? AND source_hash=? AND question_count=?
                   ORDER BY created_at DESC LIMIT 1""",
                (int(student_user_id), str(lecture_id), source_hash, len(validated)),
            ).fetchone()
            if reusable:
                return _as_dict(reusable), False
        conn.execute(
            """INSERT INTO student_quiz_sessions(
                id, generation_job_id, student_user_id, lecture_id, questions_json,
                created_at, source_hash, question_count
            ) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(generation_job_id) DO NOTHING""",
            (session_id, str(generation_job_id), int(student_user_id), str(lecture_id),
             _json(validated), created_at, source_hash, len(validated)),
        )
        row = conn.execute(
            "SELECT * FROM student_quiz_sessions WHERE generation_job_id=? AND student_user_id=?",
            (str(generation_job_id), int(student_user_id)),
        ).fetchone()
        if row is None:
            raise RuntimeError("Could not persist the quiz session.")
        created = str(row["id"]) == session_id
        return _as_dict(row), created


def get_quiz_session(session_id: str, student_user_id: int, lecture_id: str) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        row = conn.execute(
            """SELECT * FROM student_quiz_sessions
               WHERE id=? AND student_user_id=? AND lecture_id=?""",
            (str(session_id), int(student_user_id), str(lecture_id)),
        ).fetchone()
    item = _as_dict(row)
    if item:
        item["questions"] = _load_json(item.pop("questions_json", None), [])
    return item


def save_quiz_attempt(
    *,
    session_id: str,
    student_user_id: int,
    lecture_id: str,
    submission_id: str,
    answers: list[str | None],
    lecture_title: str = "",
) -> dict[str, Any]:
    submission_id = str(submission_id or "").strip()
    if not 8 <= len(submission_id) <= 100:
        raise ValueError("A valid submission identifier is required.")
    if not isinstance(answers, list) or not 1 <= len(answers) <= 10:
        raise ValueError("Submit one answer for each quiz question.")
    normalized_answers: list[str | None] = []
    for answer in answers:
        value = str(answer).upper() if answer is not None else None
        if value is not None and value not in {"A", "B", "C", "D"}:
            raise ValueError("Quiz answers must be A, B, C, D, or unanswered.")
        normalized_answers.append(value)

    with auth_store._connection() as conn:
        # Idempotent response for a client retry, even if classroom sharing
        # changed after the original accepted submission.
        prior = conn.execute(
            """SELECT result_json FROM student_quiz_attempts
               WHERE student_user_id=? AND submission_id=? AND quiz_session_id=? AND lecture_id=?
               ORDER BY attempted_at DESC LIMIT 1""",
            (int(student_user_id), submission_id, str(session_id), str(lecture_id)),
        ).fetchone()
        if prior:
            return _load_json(prior["result_json"], {})

        session = conn.execute(
            """SELECT * FROM student_quiz_sessions
               WHERE id=? AND student_user_id=? AND lecture_id=?""",
            (str(session_id), int(student_user_id), str(lecture_id)),
        ).fetchone()
        if not session:
            raise ValueError("This quiz session is unavailable. Generate the quiz again.")
        questions = _load_json(session["questions_json"], [])
        if len(questions) != len(normalized_answers):
            raise ValueError("Submit one answer for each quiz question.")

        results = []
        score = 0
        for index, (question, selected) in enumerate(zip(questions, normalized_answers), start=1):
            correct_answer = question["answer"]
            is_correct = selected == correct_answer
            score += int(is_correct)
            results.append({
                "index": index,
                "question": question["question"],
                "selected_answer": selected,
                "correct_answer": correct_answer,
                "is_correct": is_correct,
                "explanation": question.get("explanation", ""),
                "topic": str(question.get("topic") or "").strip()[:100],
            })
        total = len(questions)
        percentage = round((score / total) * 100, 2)
        attempted_at = _now()
        attempt_id = uuid.uuid4().hex
        result = {
            "attempt_id": attempt_id,
            "score": score,
            "total": total,
            "percentage": percentage,
            "results": results,
            "saved": True,
        }
        result_json = _json(result)
        answers_json = _json(results)
        classroom_ids = _classrooms_for_student_lecture(conn, student_user_id, lecture_id)
        targets: list[tuple[str | None, str]] = [(classroom_id, classroom_id) for classroom_id in classroom_ids]
        if not targets:
            targets = [(None, "")]
        for classroom_id, classroom_scope in targets:
            conn.execute(
                """INSERT INTO student_quiz_attempts(
                    id, student_user_id, classroom_id, classroom_scope, lecture_id, lecture_title,
                    quiz_session_id, submission_id, question_count, score, percentage,
                    answers_json, result_json, attempted_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (uuid.uuid4().hex, int(student_user_id), classroom_id, classroom_scope,
                 str(lecture_id), str(lecture_title or "")[:200], str(session_id),
                 submission_id, total, score, percentage, answers_json, result_json, attempted_at),
            )

    record_activity(
        student_user_id, lecture_id, "quiz_attempted",
        event_key=f"quiz-attempt:{attempt_id}",
        metadata={
            "lecture_title": str(lecture_title or "")[:200],
            "score": score,
            "total": total,
            "percentage": percentage,
            "attempted_at": attempted_at,
        },
    )
    return result


def list_faculty_classroom_activity(
    classroom_id: str, faculty_user_id: int, *, event_limit: int = 100, attempt_limit: int = 100
) -> dict[str, list[dict[str, Any]]] | None:
    event_limit = max(1, min(200, int(event_limit)))
    attempt_limit = max(1, min(200, int(attempt_limit)))
    with auth_store._connection() as conn:
        owner = conn.execute(
            "SELECT 1 FROM classrooms WHERE id=? AND faculty_user_id=?",
            (str(classroom_id), int(faculty_user_id)),
        ).fetchone()
        if not owner:
            return None
        events = conn.execute(
            """SELECT e.id, e.student_user_id, u.display_name AS student_name,
                      e.lecture_id, e.event_type, e.metadata_json, e.occurred_at
               FROM student_activity_events e
               JOIN users u ON u.id=e.student_user_id
               WHERE e.classroom_id=?
               ORDER BY e.occurred_at DESC LIMIT ?""",
            (str(classroom_id), event_limit),
        ).fetchall()
        attempts = conn.execute(
            """SELECT a.id, a.student_user_id, u.display_name AS student_name,
                      a.lecture_id, a.lecture_title, a.question_count, a.score, a.percentage,
                      a.attempted_at
               FROM student_quiz_attempts a
               JOIN users u ON u.id=a.student_user_id
               WHERE a.classroom_id=?
               ORDER BY a.attempted_at DESC LIMIT ?""",
            (str(classroom_id), attempt_limit),
        ).fetchall()
    event_items = []
    for row in events:
        item = _as_dict(row)
        item["metadata"] = _load_json(item.pop("metadata_json", None), {})
        event_items.append(item)
    return {"events": event_items, "quiz_attempts": [_as_dict(row) for row in attempts]}


def list_student_quiz_sessions(student_user_id: int, lecture_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    """List only the signed-in student's saved quizzes for one accessible lecture."""
    limit = max(1, min(100, int(limit)))
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT s.id, s.lecture_id, s.created_at, s.questions_json,
                      s.source_hash, s.question_count,
                      (SELECT COUNT(DISTINCT a.submission_id)
                       FROM student_quiz_attempts a
                       WHERE a.quiz_session_id=s.id AND a.student_user_id=s.student_user_id) AS attempt_count,
                      (SELECT MAX(a.attempted_at)
                       FROM student_quiz_attempts a
                       WHERE a.quiz_session_id=s.id AND a.student_user_id=s.student_user_id) AS last_attempted_at,
                      (SELECT a.percentage
                       FROM student_quiz_attempts a
                       WHERE a.quiz_session_id=s.id AND a.student_user_id=s.student_user_id
                       ORDER BY a.attempted_at DESC LIMIT 1) AS latest_score
               FROM student_quiz_sessions s
               WHERE s.student_user_id=? AND s.lecture_id=?
               ORDER BY s.created_at DESC, s.id DESC LIMIT ?""",
            (int(student_user_id), str(lecture_id), limit),
        ).fetchall()
    items = []
    for row in rows:
        item = _as_dict(row) or {}
        questions = _load_json(item.pop("questions_json", None), [])
        item["question_count"] = int(item.get("question_count") or (len(questions) if isinstance(questions, list) else 0))
        item["attempt_count"] = int(item.get("attempt_count") or 0)
        items.append(item)
    return items


def list_student_quiz_attempts(
    student_user_id: int, lecture_id: str, quiz_session_id: str, *, limit: int = 20,
) -> list[dict[str, Any]]:
    """Return the signed-in student's own saved grades and answer reviews."""
    limit = max(1, min(50, int(limit)))
    with auth_store._connection() as conn:
        rows = conn.execute(
            """SELECT result_json, attempted_at, submission_id
               FROM student_quiz_attempts
               WHERE student_user_id=? AND lecture_id=? AND quiz_session_id=?
               ORDER BY attempted_at DESC LIMIT ?""",
            (int(student_user_id), str(lecture_id), str(quiz_session_id), limit),
        ).fetchall()
    output = []
    seen_attempts = set()
    for row in rows:
        result = _load_json(row["result_json"], {})
        attempt_id = result.get("attempt_id") if isinstance(result, dict) else None
        dedupe = str(attempt_id or row["submission_id"])
        if dedupe in seen_attempts:
            continue
        seen_attempts.add(dedupe)
        output.append({
            "attempted_at": row["attempted_at"],
            "submission_id": row["submission_id"],
            "result": result,
        })
    return output
