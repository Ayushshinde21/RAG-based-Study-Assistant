import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import api
import auth_store
from storage import activity, analytics, classroom_content, classrooms


class TestPhase4AnalyticsStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "phase4-analytics.sqlite3"),
            "ADMIN_EMAIL": "",
            "ADMIN_PASSWORD": "",
        })
        self.env.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.faculty = auth_store.create_user(
            "faculty-phase4@example.com", "Faculty Phase 4", "faculty-password-123", "faculty"
        )
        self.other_faculty = auth_store.create_user(
            "other-faculty-phase4@example.com", "Other Faculty", "other-password-123", "faculty"
        )
        self.student = auth_store.create_user(
            "student-phase4@example.com", "=Formula Student", "student-password-123", "student"
        )
        self.student_two = auth_store.create_user(
            "student-two-phase4@example.com", "Second Student", "student-password-123", "student"
        )
        self.outsider = auth_store.create_user(
            "outsider-phase4@example.com", "Outside Student", "student-password-123", "student"
        )
        self.classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Phase 4 Analytics", "subject": "Data Science"}
        )
        invite = classrooms.create_invite(self.classroom["id"], self.faculty["id"])
        classrooms.join_classroom_by_code(self.student["id"], invite["code"])
        classrooms.join_classroom_by_code(self.student_two["id"], invite["code"])
        self.lecture_id = "phase4-shared-lecture"
        classroom_content.add_classroom_resource(
            self.classroom["id"], self.faculty["id"],
            {"id": self.lecture_id, "title": "Analytics Lecture", "num_chunks": 5},
        )

    def _cleanup(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def _save_attempt(self, student_id, generation_id, submission_id, answers):
        questions = [
            {"question": "Q1", "options": {"A": "A", "B": "B", "C": "C", "D": "D"}, "answer": "A"},
            {"question": "Q2", "options": {"A": "A", "B": "B", "C": "C", "D": "D"}, "answer": "B"},
        ]
        session, _ = activity.create_or_get_quiz_session(
            generation_id, student_id, self.lecture_id, questions
        )
        return activity.save_quiz_attempt(
            session_id=session["id"], student_user_id=student_id,
            lecture_id=self.lecture_id, submission_id=submission_id,
            answers=answers, lecture_title="Analytics Lecture",
        )

    def test_class_analytics_and_student_performance_are_aggregated_from_saved_records(self):
        activity.record_activity(
            self.student["id"], self.lecture_id, "lecture_opened", event_key="student-one-open-0001"
        )
        activity.record_activity(
            self.student["id"], self.lecture_id, "summary_accessed", event_key="student-one-summary-0001"
        )
        first_attempt = self._save_attempt(
            self.student["id"], "phase4-job-one", "phase4-submit-one-0001", ["A", "C"]
        )
        second_attempt = self._save_attempt(
            self.student_two["id"], "phase4-job-two", "phase4-submit-two-0001", ["A", "B"]
        )

        report = analytics.get_classroom_analytics(self.classroom["id"], self.faculty["id"])
        self.assertEqual(report["overview"]["total_students"], 2)
        self.assertEqual(report["overview"]["total_quiz_attempts"], 2)
        self.assertEqual(report["overview"]["average_quiz_percentage"], 75.0)
        self.assertEqual(report["overview"]["total_activity_events"], 4)
        by_id = {int(item["id"]): item for item in report["students"]}
        self.assertEqual(by_id[self.student["id"]]["quiz_attempts"], 1)
        self.assertEqual(by_id[self.student["id"]]["average_quiz_percentage"], 50.0)
        self.assertEqual(by_id[self.student_two["id"]]["latest_quiz_percentage"], 100.0)

        student_report = analytics.get_student_performance(
            self.classroom["id"], self.student["id"], self.faculty["id"]
        )
        self.assertEqual(student_report["performance"]["activity_count"], 3)
        self.assertEqual(len(student_report["recent_activity"]), 3)
        self.assertEqual(len(student_report["quiz_attempts"]), 1)
        self.assertEqual(student_report["quiz_attempts"][0]["attempt_id"] if "attempt_id" in student_report["quiz_attempts"][0] else student_report["quiz_attempts"][0]["score"], 1)

    def test_reports_are_owner_and_membership_scoped(self):
        self.assertIsNone(analytics.get_classroom_analytics(self.classroom["id"], self.other_faculty["id"]))
        self.assertIsNone(analytics.get_student_performance(
            self.classroom["id"], self.outsider["id"], self.faculty["id"]
        ))
        self.assertIsNone(analytics.get_student_performance(
            self.classroom["id"], self.student["id"], self.other_faculty["id"]
        ))
        self.assertIsNone(analytics.classroom_progress_csv(self.classroom["id"], self.other_faculty["id"]))
        self.assertIsNone(analytics.student_progress_csv(
            self.classroom["id"], self.outsider["id"], self.faculty["id"]
        ))

    def test_class_analytics_excludes_removed_students_from_current_roster_metrics(self):
        activity.record_activity(
            self.student["id"], self.lecture_id, "lecture_opened", event_key="removed-student-open-01"
        )
        self._save_attempt(
            self.student["id"], "phase4-job-removed", "phase4-submit-removed-01", ["A", "B"]
        )
        self.assertTrue(classrooms.remove_student(
            self.classroom["id"], self.student["id"], self.faculty["id"]
        ))
        report = analytics.get_classroom_analytics(self.classroom["id"], self.faculty["id"])
        self.assertEqual(report["overview"]["total_students"], 1)
        self.assertEqual(report["overview"]["total_quiz_attempts"], 0)
        self.assertEqual(report["overview"]["total_activity_events"], 0)
        self.assertEqual([int(item["id"]) for item in report["students"]], [self.student_two["id"]])

    def test_csv_reports_include_metrics_and_prevent_formula_injection(self):
        activity.record_activity(
            self.student["id"], self.lecture_id, "lecture_opened", event_key="csv-open-0001"
        )
        class_csv = analytics.classroom_progress_csv(self.classroom["id"], self.faculty["id"])
        student_csv = analytics.student_progress_csv(
            self.classroom["id"], self.student["id"], self.faculty["id"]
        )
        self.assertIn("Average Quiz %", class_csv)
        self.assertIn("Activity Events (7d)", class_csv)
        self.assertIn("'=Formula Student", class_csv)
        self.assertIn("Recent Activity", student_csv)
        self.assertIn("lecture_opened", student_csv)


class TestPhase4AnalyticsApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "phase4-api.sqlite3"),
            "ADMIN_EMAIL": "",
            "ADMIN_PASSWORD": "",
            "SESSION_COOKIE_SECURE": "0",
        })
        self.env.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        api.LOGIN_ATTEMPTS.clear()
        self.clients = []

    def _cleanup(self):
        for client in self.clients:
            client.close()
        self.env.stop()
        self.temp_dir.cleanup()

    def client(self):
        client = TestClient(api.app)
        self.clients.append(client)
        return client

    def signup(self, client, email, name, role):
        response = client.post("/api/auth/register", json={
            "email": email, "display_name": name,
            "password": "a-strong-password-2026", "role": role,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_faculty_can_read_analytics_and_download_reports_but_student_cannot(self):
        faculty_client = self.client()
        faculty = self.signup(faculty_client, "faculty-api-phase4@example.com", "Faculty", "faculty")
        classroom = faculty_client.post(
            "/api/faculty/classrooms", json={"name": "Analytics", "subject": "AI"},
            headers={"X-CSRF-Token": faculty["csrf_token"]},
        ).json()
        analytics_response = faculty_client.get(f"/api/faculty/classrooms/{classroom['id']}/analytics")
        self.assertEqual(analytics_response.status_code, 200, analytics_response.text)
        self.assertEqual(analytics_response.json()["overview"]["total_students"], 0)
        csv_response = faculty_client.get(f"/api/faculty/classrooms/{classroom['id']}/reports/progress.csv")
        self.assertEqual(csv_response.status_code, 200, csv_response.text)
        self.assertIn("text/csv", csv_response.headers.get("content-type", ""))
        self.assertIn("attachment", csv_response.headers.get("content-disposition", ""))

        student_client = self.client()
        student = self.signup(student_client, "student-api-phase4@example.com", "Student", "student")
        invite = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/invites", json={},
            headers={"X-CSRF-Token": faculty["csrf_token"]},
        ).json()
        joined = student_client.post(
            "/api/classrooms/join", json={"code": invite["code"]},
            headers={"X-CSRF-Token": student["csrf_token"]},
        )
        self.assertEqual(joined.status_code, 200, joined.text)
        individual = faculty_client.get(
            f"/api/faculty/classrooms/{classroom['id']}/students/{student['user']['id']}/performance"
        )
        self.assertEqual(individual.status_code, 200, individual.text)
        individual_csv = faculty_client.get(
            f"/api/faculty/classrooms/{classroom['id']}/students/{student['user']['id']}/report.csv"
        )
        self.assertEqual(individual_csv.status_code, 200, individual_csv.text)
        denied = student_client.get(f"/api/faculty/classrooms/{classroom['id']}/analytics")
        self.assertEqual(denied.status_code, 403)

        other_faculty_client = self.client()
        self.signup(other_faculty_client, "other-faculty-api-phase4@example.com", "Other Faculty", "faculty")
        hidden = other_faculty_client.get(f"/api/faculty/classrooms/{classroom['id']}/analytics")
        self.assertEqual(hidden.status_code, 404)


if __name__ == "__main__":
    unittest.main()
