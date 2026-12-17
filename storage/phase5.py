"""Phase 5 classroom academic-intelligence storage.

Adds classroom doubts, faculty-generated question papers, quiz-topic labels,
and faculty intervention actions. Existing Phase 1-4 records are read as-is;
no quiz scores, activity records, lecture data, or vector collections are rewritten.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import auth_store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load(value: str | None, fallback):
    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def init_phase5_db() -> None:
    """Create Phase 5 tables idempotently using additive migrations only."""
    user_id_type = "BIGINT" if auth_store.postgres_enabled() else "INTEGER"
    statements = [
        f"""CREATE TABLE IF NOT EXISTS classroom_doubts (
            id TEXT PRIMARY KEY,
            classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
            student_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lecture_id TEXT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            faculty_response TEXT NOT NULL DEFAULT '',
            answered_by {user_id_type} REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            answered_at TEXT
        )""",
        "CREATE INDEX IF NOT EXISTS idx_classroom_doubts_classroom_status ON classroom_doubts(classroom_id, status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_classroom_doubts_student ON classroom_doubts(student_user_id, created_at DESC)",
        f"""CREATE TABLE IF NOT EXISTS faculty_question_papers (
            id TEXT PRIMARY KEY,
            classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
            faculty_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lecture_id TEXT NOT NULL,
            lecture_title TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            question_type TEXT NOT NULL,
            question_count INTEGER NOT NULL,
            total_marks INTEGER NOT NULL,
            paper_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_faculty_question_papers_classroom ON faculty_question_papers(classroom_id, created_at DESC)",
        f"""CREATE TABLE IF NOT EXISTS quiz_question_topics (
            id TEXT PRIMARY KEY,
            classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
            quiz_attempt_row_id TEXT NOT NULL REFERENCES student_quiz_attempts(id) ON DELETE CASCADE,
            question_index INTEGER NOT NULL,
            topic TEXT NOT NULL,
            confidence DOUBLE PRECISION NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'ai_classifier',
            created_at TEXT NOT NULL,
            UNIQUE(quiz_attempt_row_id, question_index)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_quiz_question_topics_classroom ON quiz_question_topics(classroom_id, topic)",
        f"""CREATE TABLE IF NOT EXISTS faculty_intervention_actions (
            id TEXT PRIMARY KEY,
            classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
            student_user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason_code TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            faculty_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(classroom_id, student_user_id, reason_code)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_faculty_interventions_classroom ON faculty_intervention_actions(classroom_id, status)",
    ]
    with auth_store._connection() as conn:
        for statement in statements:
            conn.execute(statement)


def _faculty_owns_classroom(conn, classroom_id: str, faculty_user_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM classrooms WHERE id=? AND faculty_user_id=? AND is_active=TRUE",
        (str(classroom_id), int(faculty_user_id)),
    ).fetchone()
    return row is not None


def _student_is_member(conn, classroom_id: str, student_user_id: int) -> bool:
    row = conn.execute(
        """SELECT 1 FROM classroom_members m JOIN classrooms c ON c.id=m.classroom_id
           WHERE m.classroom_id=? AND m.student_user_id=? AND c.is_active=TRUE""",
        (str(classroom_id), int(student_user_id)),
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Classroom doubts / Q&A
# ---------------------------------------------------------------------------

def create_doubt(
    classroom_id: str, student_user_id: int, title: str, body: str,
    lecture_id: str | None = None,
) -> dict[str, Any]:
    title = str(title or "").strip()
    body = str(body or "").strip()
    if not title or len(title) > 160:
        raise ValueError("Doubt title must be between 1 and 160 characters.")
    if not body or len(body) > 5000:
        raise ValueError("Doubt description must be between 1 and 5,000 characters.")
    lecture_id = str(lecture_id or "").strip() or None
    now = _now()
    doubt_id = uuid.uuid4().hex
    with auth_store._connection() as conn:
        if not _student_is_member(conn, classroom_id, student_user_id):
            return None
        if lecture_id:
            shared = conn.execute(
                """SELECT 1 FROM classroom_resources r JOIN classrooms c ON c.id=r.classroom_id
                   WHERE r.classroom_id=? AND r.lecture_id=? AND c.is_active=TRUE""",
                (str(classroom_id), lecture_id),
            ).fetchone()
            if not shared:
                raise ValueError("Choose a lecture currently shared with this classroom.")
        conn.execute(
            """INSERT INTO classroom_doubts(
                id, classroom_id, student_user_id, lecture_id, title, body, status,
                faculty_response, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,'open','',?,?)""",
            (doubt_id, str(classroom_id), int(student_user_id), lecture_id,
             title, body, now, now),
        )
    return get_student_doubt(classroom_id, doubt_id, student_user_id)


def _doubt_select_sql() -> str:
    return """SELECT d.id, d.classroom_id, d.student_user_id,
                     s.display_name AS student_name, d.lecture_id, d.title, d.body,
                     d.status, d.faculty_response, d.answered_by,
                     f.display_name AS faculty_name, d.created_at, d.updated_at, d.answered_at
              FROM classroom_doubts d
              JOIN users s ON s.id=d.student_user_id
              LEFT JOIN users f ON f.id=d.answered_by"""


def list_student_doubts(classroom_id: str, student_user_id: int) -> list[dict[str, Any]] | None:
    with auth_store._connection() as conn:
        if not _student_is_member(conn, classroom_id, student_user_id):
            return None
        rows = conn.execute(
            _doubt_select_sql() + " WHERE d.classroom_id=? ORDER BY d.created_at DESC LIMIT 200",
            (str(classroom_id),),
        ).fetchall()
    return [_dict(row) for row in rows]


def list_faculty_doubts(
    classroom_id: str, faculty_user_id: int, status: str = "all", limit: int = 200,
) -> list[dict[str, Any]] | None:
    status = str(status or "all").lower()
    if status not in {"all", "open", "answered", "resolved"}:
        raise ValueError("Invalid doubt status filter.")
    limit = max(1, min(300, int(limit)))
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        params: list[Any] = [str(classroom_id)]
        where = " WHERE d.classroom_id=?"
        if status != "all":
            where += " AND d.status=?"
            params.append(status)
        params.append(limit)
        rows = conn.execute(
            _doubt_select_sql() + where + " ORDER BY CASE d.status WHEN 'open' THEN 0 WHEN 'answered' THEN 1 ELSE 2 END, d.created_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
    return [_dict(row) for row in rows]


def get_student_doubt(classroom_id: str, doubt_id: str, student_user_id: int) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        if not _student_is_member(conn, classroom_id, student_user_id):
            return None
        row = conn.execute(
            _doubt_select_sql() + " WHERE d.classroom_id=? AND d.id=?",
            (str(classroom_id), str(doubt_id)),
        ).fetchone()
    return _dict(row)


def respond_to_doubt(
    classroom_id: str, doubt_id: str, faculty_user_id: int,
    response: str, status: str = "answered",
) -> dict[str, Any] | None:
    response = str(response or "").strip()
    status = str(status or "answered").lower()
    if not response or len(response) > 5000:
        raise ValueError("Faculty response must be between 1 and 5,000 characters.")
    if status not in {"answered", "resolved"}:
        raise ValueError("Doubt status must be answered or resolved.")
    now = _now()
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        cur = conn.execute(
            """UPDATE classroom_doubts SET faculty_response=?, status=?, answered_by=?,
                      answered_at=?, updated_at=?
               WHERE classroom_id=? AND id=?""",
            (response, status, int(faculty_user_id), now, now, str(classroom_id), str(doubt_id)),
        )
        if cur.rowcount <= 0:
            return None
    with auth_store._connection() as conn:
        row = conn.execute(
            _doubt_select_sql() + " WHERE d.classroom_id=? AND d.id=?",
            (str(classroom_id), str(doubt_id)),
        ).fetchone()
    return _dict(row)


# ---------------------------------------------------------------------------
# Faculty-generated question papers
# ---------------------------------------------------------------------------

def save_question_paper(
    classroom_id: str, faculty_user_id: int, lecture_id: str,
    lecture_title: str, title: str, difficulty: str, question_type: str,
    questions: list[dict[str, Any]], instructions: str = "",
) -> dict[str, Any] | None:
    if not isinstance(questions, list) or not questions:
        raise ValueError("A question paper must contain at least one question.")
    now = _now()
    paper_id = uuid.uuid4().hex
    total_marks = sum(int(item.get("marks") or 0) for item in questions)
    paper = {
        "id": paper_id,
        "title": str(title or "Question Paper")[:160],
        "difficulty": str(difficulty),
        "question_type": str(question_type),
        "lecture_id": str(lecture_id),
        "lecture_title": str(lecture_title or "")[:200],
        "questions": questions,
        "question_count": len(questions),
        "total_marks": total_marks,
        "instructions": str(instructions or "Answer all questions.")[:1000],
        "created_at": now,
    }
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        shared = conn.execute(
            """SELECT 1 FROM classroom_resources WHERE classroom_id=? AND lecture_id=?
               AND faculty_user_id=?""",
            (str(classroom_id), str(lecture_id), int(faculty_user_id)),
        ).fetchone()
        if not shared:
            return None
        conn.execute(
            """INSERT INTO faculty_question_papers(
                id, classroom_id, faculty_user_id, lecture_id, lecture_title, title,
                difficulty, question_type, question_count, total_marks, paper_json, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (paper_id, str(classroom_id), int(faculty_user_id), str(lecture_id),
             paper["lecture_title"], paper["title"], str(difficulty), str(question_type),
             len(questions), total_marks, _json(paper), now),
        )
    return paper


def list_question_papers(classroom_id: str, faculty_user_id: int, limit: int = 30) -> list[dict[str, Any]] | None:
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        rows = conn.execute(
            """SELECT id, classroom_id, lecture_id, lecture_title, title, difficulty,
                      question_type, question_count, total_marks, created_at
               FROM faculty_question_papers WHERE classroom_id=? AND faculty_user_id=?
               ORDER BY created_at DESC LIMIT ?""",
            (str(classroom_id), int(faculty_user_id), max(1, min(100, int(limit)))),
        ).fetchall()
    return [_dict(row) for row in rows]


def get_question_paper(classroom_id: str, paper_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        row = conn.execute(
            "SELECT paper_json FROM faculty_question_papers WHERE classroom_id=? AND id=? AND faculty_user_id=?",
            (str(classroom_id), str(paper_id), int(faculty_user_id)),
        ).fetchone()
    return _load(row["paper_json"], None) if row else None


# ---------------------------------------------------------------------------
# AI topic classification support and topic outcome aggregation
# ---------------------------------------------------------------------------

def list_unclassified_quiz_questions(
    classroom_id: str, faculty_user_id: int, limit: int = 25,
) -> list[dict[str, Any]] | None:
    """Return recent quiz questions without topic metadata/classification."""
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        rows = conn.execute(
            """SELECT a.id AS attempt_row_id, a.student_user_id, a.lecture_id,
                      a.lecture_title, a.result_json, s.questions_json
               FROM student_quiz_attempts a
               JOIN classroom_members m ON m.classroom_id=a.classroom_id
                                        AND m.student_user_id=a.student_user_id
               JOIN student_quiz_sessions s ON s.id=a.quiz_session_id
               WHERE a.classroom_id=?
               ORDER BY a.attempted_at DESC LIMIT 200""",
            (str(classroom_id),),
        ).fetchall()
        saved_rows = conn.execute(
            "SELECT quiz_attempt_row_id, question_index FROM quiz_question_topics WHERE classroom_id=?",
            (str(classroom_id),),
        ).fetchall()
    saved = {(str(row["quiz_attempt_row_id"]), int(row["question_index"])) for row in saved_rows}
    pending: list[dict[str, Any]] = []
    for row in rows:
        attempt_row_id = str(row["attempt_row_id"])
        questions = _load(row["questions_json"], [])
        result = _load(row["result_json"], {})
        results = result.get("results", []) if isinstance(result, dict) else []
        if not isinstance(questions, list) or not isinstance(results, list):
            continue
        for index, question in enumerate(questions):
            if not isinstance(question, dict) or index >= len(results):
                continue
            result_item = results[index] if isinstance(results[index], dict) else {}
            if str(question.get("topic") or result_item.get("topic") or "").strip():
                continue
            if (attempt_row_id, index) in saved:
                continue
            pending.append({
                "key": f"{attempt_row_id}:{index}",
                "attempt_row_id": attempt_row_id,
                "question_index": index,
                "student_user_id": int(row["student_user_id"]),
                "lecture_id": str(row["lecture_id"]),
                "lecture_title": str(row["lecture_title"] or ""),
                "question": str(question.get("question") or result_item.get("question") or "")[:1800],
                "options": question.get("options") if isinstance(question.get("options"), dict) else {},
                "explanation": str(question.get("explanation") or result_item.get("explanation") or "")[:1000],
                "is_correct": bool(result_item.get("is_correct")),
            })
            if len(pending) >= max(1, min(50, int(limit))):
                return pending
    return pending


def save_question_topic_classifications(
    classroom_id: str, faculty_user_id: int, classifications: list[dict[str, Any]],
) -> int | None:
    if not isinstance(classifications, list):
        raise ValueError("Topic classifications must be a list.")
    inserted = 0
    now = _now()
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        for item in classifications:
            attempt_row_id = str(item.get("attempt_row_id") or "")
            index = int(item.get("question_index", -1))
            topic = str(item.get("topic") or "").strip()[:100]
            confidence = max(0.0, min(1.0, float(item.get("confidence") or 0)))
            if not attempt_row_id or index < 0 or not topic:
                continue
            if topic.lower() in {"unclassified", "unknown"}:
                topic = "Unclassified"
                confidence = 0.0
            eligible = conn.execute(
                """SELECT 1 FROM student_quiz_attempts a
                   JOIN classroom_members m ON m.classroom_id=a.classroom_id
                                            AND m.student_user_id=a.student_user_id
                   WHERE a.id=? AND a.classroom_id=?""",
                (attempt_row_id, str(classroom_id)),
            ).fetchone()
            if not eligible:
                continue
            cur = conn.execute(
                """INSERT INTO quiz_question_topics(
                    id, classroom_id, quiz_attempt_row_id, question_index, topic,
                    confidence, source, created_at
                ) VALUES(?,?,?,?,?,?,'ai_classifier',?)
                ON CONFLICT(quiz_attempt_row_id, question_index) DO NOTHING""",
                (uuid.uuid4().hex, str(classroom_id), attempt_row_id, index,
                 topic, confidence, now),
            )
            inserted += max(0, int(cur.rowcount or 0))
    return inserted


def get_classroom_topic_outcomes(
    classroom_id: str, faculty_user_id: int,
) -> dict[str, Any] | None:
    """Aggregate actual server-graded question results by topic and student."""
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        rows = conn.execute(
            """SELECT a.id AS attempt_row_id, a.student_user_id, a.lecture_id,
                      a.lecture_title, a.attempted_at, a.result_json, s.questions_json
               FROM student_quiz_attempts a
               JOIN classroom_members m ON m.classroom_id=a.classroom_id
                                        AND m.student_user_id=a.student_user_id
               JOIN student_quiz_sessions s ON s.id=a.quiz_session_id
               WHERE a.classroom_id=? ORDER BY a.attempted_at DESC""",
            (str(classroom_id),),
        ).fetchall()
        mapping_rows = conn.execute(
            "SELECT quiz_attempt_row_id, question_index, topic, confidence FROM quiz_question_topics WHERE classroom_id=?",
            (str(classroom_id),),
        ).fetchall()
    mapped = {
        (str(item["quiz_attempt_row_id"]), int(item["question_index"])): _dict(item)
        for item in mapping_rows
    }
    class_buckets: dict[str, dict[str, Any]] = {}
    student_buckets: dict[int, dict[str, dict[str, Any]]] = {}
    unclassified = 0
    total = 0
    for row in rows:
        attempt_id = str(row["attempt_row_id"])
        sid = int(row["student_user_id"])
        questions = _load(row["questions_json"], [])
        result = _load(row["result_json"], {})
        results = result.get("results", []) if isinstance(result, dict) else []
        if not isinstance(questions, list) or not isinstance(results, list):
            continue
        for index, result_item in enumerate(results):
            if not isinstance(result_item, dict):
                continue
            question = questions[index] if index < len(questions) and isinstance(questions[index], dict) else {}
            mapping = mapped.get((attempt_id, index)) or {}
            topic = str(question.get("topic") or result_item.get("topic") or mapping.get("topic") or "").strip()
            if not topic or topic.lower() in {"unclassified", "unknown"}:
                unclassified += 1
                continue
            total += 1
            correct = bool(result_item.get("is_correct"))
            for bucket in (class_buckets.setdefault(topic, {"topic": topic, "correct": 0, "responses": 0, "students": set(), "lecture_titles": set()}),
                           student_buckets.setdefault(sid, {}).setdefault(topic, {"topic": topic, "correct": 0, "responses": 0, "lecture_titles": set()})):
                bucket["responses"] += 1
                bucket["correct"] += int(correct)
                bucket["lecture_titles"].add(str(row["lecture_title"] or "") or str(row["lecture_id"]))
                if "students" in bucket:
                    bucket["students"].add(sid)

    def finalize(bucket: dict[str, Any], *, min_responses: int = 3, weak_threshold: float = 70.0) -> dict[str, Any]:
        responses = int(bucket["responses"])
        correct = int(bucket["correct"])
        accuracy = round(correct / responses * 100, 2) if responses else 0.0
        return {
            "topic": bucket["topic"], "correct_answers": correct, "responses": responses,
            "accuracy": accuracy,
            "students_impacted": len(bucket.get("students", set())),
            "lecture_titles": sorted(item for item in bucket["lecture_titles"] if item),
            "needs_attention": responses >= min_responses and accuracy < weak_threshold,
            "minimum_responses": min_responses,
        }

    topics = sorted((finalize(bucket) for bucket in class_buckets.values()), key=lambda x: (x["accuracy"], -x["responses"]))
    student_topics = {
        str(sid): sorted((finalize(bucket, min_responses=2, weak_threshold=60.0) for bucket in topic_map.values()),
                         key=lambda x: (x["accuracy"], -x["responses"]))
        for sid, topic_map in student_buckets.items()
    }
    return {
        "topics": topics,
        "student_topics": student_topics,
        "total_classified_responses": total,
        "unclassified_responses": unclassified,
        "weak_topic_threshold_percent": 70,
        "minimum_responses_for_class_flag": 3,
    }


# ---------------------------------------------------------------------------
# Faculty intervention follow-up state
# ---------------------------------------------------------------------------

_INTERVENTION_STATUSES = {"open", "in_progress", "resolved", "dismissed"}


def list_intervention_actions(classroom_id: str, faculty_user_id: int) -> dict[tuple[int, str], dict[str, Any]] | None:
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        rows = conn.execute(
            """SELECT a.student_user_id, a.reason_code, a.status, a.faculty_note,
                      a.created_at, a.updated_at
               FROM faculty_intervention_actions a
               JOIN classroom_members m ON m.classroom_id=a.classroom_id
                                        AND m.student_user_id=a.student_user_id
               WHERE a.classroom_id=?""",
            (str(classroom_id),),
        ).fetchall()
    return {(int(row["student_user_id"]), str(row["reason_code"])): _dict(row) for row in rows}


def update_intervention_action(
    classroom_id: str, student_user_id: int, reason_code: str,
    faculty_user_id: int, status: str, faculty_note: str = "",
) -> dict[str, Any] | None:
    status = str(status or "open").strip().lower()
    faculty_note = str(faculty_note or "").strip()
    if status not in _INTERVENTION_STATUSES:
        raise ValueError("Invalid intervention status.")
    if len(faculty_note) > 2000:
        raise ValueError("Faculty note must be at most 2,000 characters.")
    now = _now()
    with auth_store._connection() as conn:
        if not _faculty_owns_classroom(conn, classroom_id, faculty_user_id):
            return None
        if not _student_is_member(conn, classroom_id, student_user_id):
            return None
        conn.execute(
            """INSERT INTO faculty_intervention_actions(
                id, classroom_id, student_user_id, reason_code, status, faculty_note, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(classroom_id, student_user_id, reason_code)
            DO UPDATE SET status=excluded.status, faculty_note=excluded.faculty_note, updated_at=excluded.updated_at""",
            (uuid.uuid4().hex, str(classroom_id), int(student_user_id), str(reason_code),
             status, faculty_note, now, now),
        )
        row = conn.execute(
            """SELECT student_user_id, reason_code, status, faculty_note, created_at, updated_at
               FROM faculty_intervention_actions
               WHERE classroom_id=? AND student_user_id=? AND reason_code=?""",
            (str(classroom_id), int(student_user_id), str(reason_code)),
        ).fetchone()
    return _dict(row)


def build_faculty_intervention_suggestions(
    classroom_id: str, faculty_user_id: int,
    classroom_analytics: dict[str, Any], topic_outcomes: dict[str, Any],
) -> list[dict[str, Any]] | None:
    """Combine transparent, low-risk indicators with faculty-managed follow-up state."""
    actions = list_intervention_actions(classroom_id, faculty_user_id)
    if actions is None:
        return None
    from datetime import timedelta
    from storage.analytics import _now as analytics_now, _parse_time

    now = analytics_now()
    members = classroom_analytics.get("students") or []
    student_topics = topic_outcomes.get("student_topics") or {}
    suggestions: list[dict[str, Any]] = []

    def add(student: dict[str, Any], reason_code: str, severity: str, summary: str, recommendations: list[str], topic: str = ""):
        student_id = int(student["id"])
        state = actions.get((student_id, reason_code)) or {}
        suggestions.append({
            "student_user_id": student_id,
            "student_name": student.get("display_name") or "Student",
            "student_email": student.get("email") or "",
            "reason_code": reason_code,
            "topic": topic,
            "severity": severity,
            "summary": summary,
            "recommended_actions": recommendations,
            "status": state.get("status") or "open",
            "faculty_note": state.get("faculty_note") or "",
            "updated_at": state.get("updated_at"),
        })

    for student in members:
        student_id = int(student["id"])
        attempts = int(student.get("quiz_attempts") or 0)
        average = student.get("average_quiz_percentage")
        if attempts >= 2 and average is not None and float(average) < 60:
            add(
                student, "low_quiz_average", "high",
                f"Average quiz score is {float(average):.1f}% across {attempts} saved attempts.",
                ["Review the student's recent quiz results.", "Recommend a guided revision of the relevant shared lecture material.", "Check understanding in a short faculty discussion."],
            )

        weak_for_student = student_topics.get(str(student_id), [])
        for topic_result in weak_for_student:
            if not topic_result.get("needs_attention"):
                continue
            topic = str(topic_result.get("topic") or "").strip()
            if not topic:
                continue
            import re
            slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:48] or "topic"
            reason_code = f"weak_topic:{slug}"
            titles = topic_result.get("lecture_titles") or []
            resource_hint = titles[0] if titles else "the relevant shared lecture"
            add(
                student, reason_code, "medium",
                f"Quiz accuracy for {topic} is {topic_result['accuracy']:.1f}% ({topic_result['correct_answers']}/{topic_result['responses']} answers).",
                [f"Recommend revising {topic} in {resource_hint}.", "Discuss one or two practice questions to check understanding."],
                topic=topic,
            )

        activity_count = int(student.get("activity_count") or 0)
        last_active = _parse_time(student.get("last_active_at"))
        if activity_count > 0 and last_active and last_active < now - timedelta(days=14):
            add(
                student, "no_recent_recorded_activity", "low",
                "No recorded action on shared classroom learning materials in the last 14 days. This is not attendance evidence.",
                ["Check in with the student before drawing conclusions.", "Confirm whether they need help accessing or understanding the shared material."],
            )

    suggestions.sort(key=lambda item: ({"high": 0, "medium": 1, "low": 2}.get(item["severity"], 3), item["student_name"].lower(), item["reason_code"]))
    return suggestions
