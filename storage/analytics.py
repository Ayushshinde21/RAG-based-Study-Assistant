"""Phase 4 faculty analytics and progress-report queries.

This module reads only Phase 1-3 classroom, activity, and quiz-attempt data.
It creates no tables and does not mutate student learning records.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import auth_store


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _student_rows(conn, classroom_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT u.id, u.display_name, u.email, m.joined_at,
                  (SELECT COUNT(*) FROM student_activity_events e
                   WHERE e.classroom_id=? AND e.student_user_id=u.id) AS activity_count,
                  (SELECT COUNT(*) FROM student_activity_events e
                   WHERE e.classroom_id=? AND e.student_user_id=u.id
                     AND e.occurred_at>=?) AS activity_count_7d,
                  (SELECT COUNT(DISTINCT e.lecture_id) FROM student_activity_events e
                   WHERE e.classroom_id=? AND e.student_user_id=u.id) AS lectures_accessed,
                  (SELECT MAX(e.occurred_at) FROM student_activity_events e
                   WHERE e.classroom_id=? AND e.student_user_id=u.id) AS last_active_at,
                  (SELECT COUNT(*) FROM student_quiz_attempts a
                   WHERE a.classroom_id=? AND a.student_user_id=u.id) AS quiz_attempts,
                  (SELECT AVG(a.percentage) FROM student_quiz_attempts a
                   WHERE a.classroom_id=? AND a.student_user_id=u.id) AS average_quiz_percentage,
                  (SELECT a.percentage FROM student_quiz_attempts a
                   WHERE a.classroom_id=? AND a.student_user_id=u.id
                   ORDER BY a.attempted_at DESC LIMIT 1) AS latest_quiz_percentage,
                  (SELECT MAX(a.attempted_at) FROM student_quiz_attempts a
                   WHERE a.classroom_id=? AND a.student_user_id=u.id) AS latest_quiz_at
           FROM classroom_members m
           JOIN users u ON u.id=m.student_user_id
           WHERE m.classroom_id=?
           ORDER BY LOWER(u.display_name), LOWER(u.email)""",
        (classroom_id, classroom_id, _iso(_now() - timedelta(days=7)),
         classroom_id, classroom_id, classroom_id, classroom_id, classroom_id,
         classroom_id, classroom_id),
    ).fetchall()
    result = []
    for row in rows:
        item = _dict(row) or {}
        avg = item.get("average_quiz_percentage")
        latest = item.get("latest_quiz_percentage")
        item["average_quiz_percentage"] = round(float(avg), 2) if avg is not None else None
        item["latest_quiz_percentage"] = round(float(latest), 2) if latest is not None else None
        item["activity_count"] = int(item.get("activity_count") or 0)
        item["activity_count_7d"] = int(item.get("activity_count_7d") or 0)
        item["lectures_accessed"] = int(item.get("lectures_accessed") or 0)
        item["quiz_attempts"] = int(item.get("quiz_attempts") or 0)
        item["active_last_7_days"] = bool(item.get("last_active_at") and item["last_active_at"] >= _iso(_now() - timedelta(days=7)))
        result.append(item)
    return result


def _weekly_trend(attempts: list[dict[str, Any]], weeks: int = 6) -> list[dict[str, Any]]:
    today = _now().date()
    current_monday = today - timedelta(days=today.weekday())
    buckets: dict[str, list[float]] = {}
    for attempt in attempts:
        at = _parse_time(attempt.get("attempted_at"))
        if at is None:
            continue
        monday = at.date() - timedelta(days=at.date().weekday())
        key = monday.isoformat()
        buckets.setdefault(key, []).append(float(attempt.get("percentage") or 0))
    result = []
    for offset in reversed(range(weeks)):
        monday = current_monday - timedelta(weeks=offset)
        key = monday.isoformat()
        scores = buckets.get(key, [])
        result.append({
            "week_start": key,
            "attempts": len(scores),
            "average_percentage": round(sum(scores) / len(scores), 2) if scores else None,
        })
    return result


def get_classroom_analytics(classroom_id: str, faculty_user_id: int) -> dict[str, Any] | None:
    """Return read-only classroom aggregates and a roster with per-student metrics."""
    with auth_store._connection() as conn:
        classroom_row = conn.execute(
            "SELECT id, name, subject, faculty_user_id FROM classrooms WHERE id=? AND faculty_user_id=?",
            (str(classroom_id), int(faculty_user_id)),
        ).fetchone()
        if not classroom_row:
            return None
        students = _student_rows(conn, str(classroom_id))
        event_rows = conn.execute(
            """SELECT e.event_type, COUNT(*) AS event_count
               FROM student_activity_events e
               JOIN classroom_members m ON m.classroom_id=e.classroom_id
                                        AND m.student_user_id=e.student_user_id
               WHERE e.classroom_id=? GROUP BY e.event_type""",
            (str(classroom_id),),
        ).fetchall()
        attempt_rows = conn.execute(
            """SELECT a.percentage, a.attempted_at FROM student_quiz_attempts a
               JOIN classroom_members m ON m.classroom_id=a.classroom_id
                                        AND m.student_user_id=a.student_user_id
               WHERE a.classroom_id=? ORDER BY a.attempted_at""",
            (str(classroom_id),),
        ).fetchall()
        active_row = conn.execute(
            """SELECT COUNT(DISTINCT e.student_user_id) AS total
               FROM student_activity_events e
               JOIN classroom_members m ON m.classroom_id=e.classroom_id
                                        AND m.student_user_id=e.student_user_id
               WHERE e.classroom_id=? AND e.occurred_at>=?""",
            (str(classroom_id), _iso(_now() - timedelta(days=7))),
        ).fetchone()
        activity_total = sum(int(row["event_count"] or 0) for row in event_rows)

    attempts = [_dict(row) or {} for row in attempt_rows]
    scores = [float(row.get("percentage") or 0) for row in attempts]
    buckets = [0, 0, 0, 0]
    for score in scores:
        if score < 50:
            buckets[0] += 1
        elif score < 70:
            buckets[1] += 1
        elif score < 85:
            buckets[2] += 1
        else:
            buckets[3] += 1
    overview = {
        "total_students": len(students),
        "active_students_7d": int((_dict(active_row) or {}).get("total") or 0),
        "total_activity_events": activity_total,
        "total_quiz_attempts": len(attempts),
        "students_with_quiz_attempts": sum(1 for item in students if item["quiz_attempts"]),
        "average_quiz_percentage": round(sum(scores) / len(scores), 2) if scores else None,
        "activity_by_type": {str(row["event_type"]): int(row["event_count"] or 0) for row in event_rows},
        "score_distribution": [
            {"range": "0–49%", "attempts": buckets[0]},
            {"range": "50–69%", "attempts": buckets[1]},
            {"range": "70–84%", "attempts": buckets[2]},
            {"range": "85–100%", "attempts": buckets[3]},
        ],
    }
    return {
        "classroom": _dict(classroom_row),
        "overview": overview,
        "students": students,
        "weekly_quiz_trend": _weekly_trend(attempts),
        "generated_at": _iso(_now()),
    }


def get_student_performance(
    classroom_id: str, student_user_id: int, faculty_user_id: int,
    *, event_limit: int = 100, attempt_limit: int = 100,
) -> dict[str, Any] | None:
    """Return a student report only when the requesting faculty owns the class and the student is enrolled."""
    with auth_store._connection() as conn:
        owner = conn.execute(
            "SELECT 1 FROM classrooms WHERE id=? AND faculty_user_id=?",
            (str(classroom_id), int(faculty_user_id)),
        ).fetchone()
        if not owner:
            return None
        member = conn.execute(
            """SELECT u.id, u.display_name, u.email, m.joined_at
               FROM classroom_members m JOIN users u ON u.id=m.student_user_id
               WHERE m.classroom_id=? AND m.student_user_id=?""",
            (str(classroom_id), int(student_user_id)),
        ).fetchone()
        if not member:
            return None
        metric_rows = _student_rows(conn, str(classroom_id))
        metrics = next((item for item in metric_rows if int(item["id"]) == int(student_user_id)), None)
        events = conn.execute(
            """SELECT id, event_type, lecture_id, metadata_json, occurred_at
               FROM student_activity_events WHERE classroom_id=? AND student_user_id=?
               ORDER BY occurred_at DESC LIMIT ?""",
            (str(classroom_id), int(student_user_id), max(1, min(200, int(event_limit)))),
        ).fetchall()
        attempts = conn.execute(
            """SELECT id, lecture_id, lecture_title, question_count, score, percentage, attempted_at
               FROM student_quiz_attempts WHERE classroom_id=? AND student_user_id=?
               ORDER BY attempted_at DESC LIMIT ?""",
            (str(classroom_id), int(student_user_id), max(1, min(200, int(attempt_limit)))),
        ).fetchall()
    event_items = []
    import json
    for row in events:
        item = _dict(row) or {}
        try:
            item["metadata"] = json.loads(item.pop("metadata_json", "{}") or "{}")
        except (TypeError, ValueError):
            item["metadata"] = {}
        event_items.append(item)
    return {
        "student": _dict(member),
        "performance": metrics or {},
        "recent_activity": event_items,
        "quiz_attempts": [_dict(row) for row in attempts],
        "generated_at": _iso(_now()),
    }


def _csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    # Prevent CSV formula execution when opened in spreadsheet software.
    first_non_space = text.lstrip(" \t\r\n")[:1]
    if first_non_space in {"=", "+", "-", "@"} or text.startswith(("\t", "\r", "\n")):
        text = "'" + text
    return text


def classroom_progress_csv(classroom_id: str, faculty_user_id: int) -> str | None:
    report = get_classroom_analytics(classroom_id, faculty_user_id)
    if report is None:
        return None
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Student Progress Report", _csv_cell(report["classroom"]["name"])])
    writer.writerow(["Subject", _csv_cell(report["classroom"]["subject"])])
    writer.writerow(["Generated at (UTC)", report["generated_at"]])
    writer.writerow([])
    writer.writerow([
        "Student ID", "Student Name", "Email", "Joined At", "Activity Events",
        "Activity Events (7d)", "Shared Lectures Accessed", "Quiz Attempts",
        "Average Quiz %", "Latest Quiz %", "Last Activity (UTC)",
    ])
    for student in report["students"]:
        writer.writerow([_csv_cell(student.get(key)) for key in (
            "id", "display_name", "email", "joined_at", "activity_count", "activity_count_7d",
            "lectures_accessed", "quiz_attempts", "average_quiz_percentage",
            "latest_quiz_percentage", "last_active_at",
        )])
    return output.getvalue()


def student_progress_csv(
    classroom_id: str, student_user_id: int, faculty_user_id: int,
) -> str | None:
    report = get_student_performance(classroom_id, student_user_id, faculty_user_id)
    if report is None:
        return None
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    student = report["student"]
    performance = report["performance"]
    writer.writerow(["Student Progress Report", _csv_cell(student.get("display_name"))])
    writer.writerow(["Email", _csv_cell(student.get("email"))])
    writer.writerow(["Joined At", student.get("joined_at")])
    writer.writerow(["Generated at (UTC)", report["generated_at"]])
    writer.writerow([])
    writer.writerow(["Metric", "Value"])
    for label, key in (
        ("Total activity events", "activity_count"),
        ("Activity events (7 days)", "activity_count_7d"),
        ("Shared lectures accessed", "lectures_accessed"),
        ("Quiz attempts", "quiz_attempts"),
        ("Average quiz percentage", "average_quiz_percentage"),
        ("Latest quiz percentage", "latest_quiz_percentage"),
        ("Last activity (UTC)", "last_active_at"),
    ):
        writer.writerow([label, _csv_cell(performance.get(key))])
    writer.writerow([])
    writer.writerow(["Recent Activity", "Lecture ID", "Occurred At (UTC)", "Details"])
    for event in report["recent_activity"]:
        metadata = event.get("metadata") or {}
        detail = metadata.get("lecture_title") or event.get("event_type")
        writer.writerow([_csv_cell(event.get("event_type")), _csv_cell(event.get("lecture_id")),
                         _csv_cell(event.get("occurred_at")), _csv_cell(detail)])
    writer.writerow([])
    writer.writerow(["Quiz Attempts", "Score", "Question Count", "Percentage", "Attempted At (UTC)", "Lecture"])
    for attempt in report["quiz_attempts"]:
        writer.writerow(["Quiz", attempt.get("score"), attempt.get("question_count"),
                         attempt.get("percentage"), _csv_cell(attempt.get("attempted_at")),
                         _csv_cell(attempt.get("lecture_title") or attempt.get("lecture_id"))])
    return output.getvalue()


def safe_filename(value: str, fallback: str = "progress-report") -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", str(value or "").strip()).strip("-")
    return (stem[:60] or fallback) + ".csv"
