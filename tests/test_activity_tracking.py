import os
import tempfile
import unittest
import types
from pathlib import Path
from unittest import mock

import api
import auth_store
from storage import activity, classroom_content, classrooms


class TestActivityStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "phase3-activity.sqlite3"),
            "ADMIN_EMAIL": "",
            "ADMIN_PASSWORD": "",
        })
        self.env.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.faculty = auth_store.create_user(
            "faculty-phase3@example.com", "Faculty Phase 3", "faculty-password-123", "faculty"
        )
        self.other_faculty = auth_store.create_user(
            "other-faculty-phase3@example.com", "Other Faculty", "other-password-123", "faculty"
        )
        self.student = auth_store.create_user(
            "student-phase3@example.com", "Student Phase 3", "student-password-123", "student"
        )
        self.outsider = auth_store.create_user(
            "outsider-phase3@example.com", "Outside Student", "outside-password-123", "student"
        )
        self.classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Phase 3 DS", "subject": "Data Structures"}
        )
        invite = classrooms.create_invite(self.classroom["id"], self.faculty["id"])
        classrooms.join_classroom_by_code(self.student["id"], invite["code"])
        self.lecture_id = "phase3-shared-lecture"
        classroom_content.add_classroom_resource(
            self.classroom["id"], self.faculty["id"],
            {"id": self.lecture_id, "title": "Trees and Graphs", "num_chunks": 4},
        )

    def _cleanup(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def questions(self):
        return [
            {
                "question": "Which traversal uses a queue?",
                "options": {"A": "BFS", "B": "DFS", "C": "Inorder", "D": "Postorder"},
                "answer": "A",
                "explanation": "Breadth-first search explores level by level using a queue.",
            },
            {
                "question": "Which structure supports LIFO?",
                "options": {"A": "Queue", "B": "Stack", "C": "Graph", "D": "Tree"},
                "answer": "B",
                "explanation": "A stack follows last-in, first-out order.",
            },
        ]

    def test_activity_is_idempotent_and_scoped_to_active_shared_classrooms(self):
        inserted = activity.record_activity(
            self.student["id"], self.lecture_id, "lecture_opened",
            event_key="open-event-0001", metadata={"lecture_title": "Trees and Graphs"},
        )
        repeated = activity.record_activity(
            self.student["id"], self.lecture_id, "lecture_opened",
            event_key="open-event-0001", metadata={"lecture_title": "Trees and Graphs"},
        )
        outside = activity.record_activity(
            self.outsider["id"], self.lecture_id, "lecture_opened", event_key="outside-event-0001"
        )
        self.assertEqual(inserted, 1)
        self.assertEqual(repeated, 0)
        self.assertEqual(outside, 0)
        data = activity.list_faculty_classroom_activity(
            self.classroom["id"], self.faculty["id"]
        )
        self.assertEqual(len(data["events"]), 1)
        self.assertEqual(data["events"][0]["student_name"], "Student Phase 3")
        self.assertEqual(data["events"][0]["metadata"]["lecture_title"], "Trees and Graphs")
        self.assertIsNone(activity.list_faculty_classroom_activity(
            self.classroom["id"], self.other_faculty["id"]
        ))

    def test_quiz_is_graded_from_server_answer_key_and_retry_is_idempotent(self):
        session, created = activity.create_or_get_quiz_session(
            "generation-job-phase3", self.student["id"], self.lecture_id, self.questions()
        )
        same_session, created_again = activity.create_or_get_quiz_session(
            "generation-job-phase3", self.student["id"], self.lecture_id, self.questions()
        )
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(session["id"], same_session["id"])

        result = activity.save_quiz_attempt(
            session_id=session["id"],
            student_user_id=self.student["id"],
            lecture_id=self.lecture_id,
            submission_id="phase3-submission-0001",
            answers=["A", "C"],
            lecture_title="Trees and Graphs",
        )
        retry = activity.save_quiz_attempt(
            session_id=session["id"],
            student_user_id=self.student["id"],
            lecture_id=self.lecture_id,
            submission_id="phase3-submission-0001",
            answers=["B", "B"],
            lecture_title="Trees and Graphs",
        )
        self.assertEqual(result["score"], 1)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["percentage"], 50.0)
        self.assertEqual(retry["attempt_id"], result["attempt_id"])
        self.assertTrue(result["results"][0]["is_correct"])
        self.assertFalse(result["results"][1]["is_correct"])

        data = activity.list_faculty_classroom_activity(
            self.classroom["id"], self.faculty["id"]
        )
        self.assertEqual(len(data["quiz_attempts"]), 1)
        self.assertEqual(data["quiz_attempts"][0]["score"], 1)
        self.assertEqual(data["quiz_attempts"][0]["lecture_title"], "Trees and Graphs")
        self.assertIn("quiz_attempted", [event["event_type"] for event in data["events"]])

    def test_quiz_session_is_bound_to_student_and_lecture(self):
        session, _ = activity.create_or_get_quiz_session(
            "generation-job-phase3-bound", self.student["id"], self.lecture_id, self.questions()
        )
        self.assertIsNone(activity.get_quiz_session(session["id"], self.outsider["id"], self.lecture_id))
        self.assertIsNone(activity.get_quiz_session(session["id"], self.student["id"], "another-lecture"))
        with self.assertRaisesRegex(ValueError, "unavailable"):
            activity.save_quiz_attempt(
                session_id=session["id"], student_user_id=self.outsider["id"],
                lecture_id=self.lecture_id, submission_id="outside-submission-001",
                answers=["A", "B"],
            )

    def test_invalid_event_types_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            activity.record_activity(self.student["id"], self.lecture_id, "chat_text_saved")


class TestQuizAttemptApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "phase3-api.sqlite3"),
            "ADMIN_EMAIL": "",
            "ADMIN_PASSWORD": "",
        })
        self.env.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.student = auth_store.create_user(
            "api-student-phase3@example.com", "API Student", "student-password-123", "student"
        )

    def _cleanup(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_legacy_sync_quiz_route_also_hides_answer_key(self):
        lecture_id = "sync-api-phase3-lecture"
        questions = [{
            "question": "What does FIFO mean?",
            "options": {"A": "First in first out", "B": "Last in first out", "C": "Random", "D": "Sorted"},
            "answer": "A",
            "explanation": "A queue follows first-in, first-out order.",
        }]
        with mock.patch.dict("sys.modules", {"features.quiz_generator": types.SimpleNamespace(generate_quiz=lambda *args, **kwargs: questions)}), \
             mock.patch.object(api, "require_lecture_access", return_value={"id": lecture_id, "title": "Queues"}), \
             mock.patch.object(api, "get_runtime", return_value={"docs": []}), \
             mock.patch.object(api, "get_or_generate_content", return_value=__import__("json").dumps(questions)), \
             mock.patch.object(api, "_record_student_activity", return_value=1):
            response = api.quiz(
                lecture_id, api.QuizRequest(num_questions=1),
                {"id": self.student["id"], "role": "student"},
            )
        self.assertNotIn("answer", response["questions"][0])
        self.assertNotIn("explanation", response["questions"][0])
        self.assertTrue(response["quiz_id"])

    def test_generation_job_status_hides_answer_key_and_attempt_api_grades(self):
        lecture_id = "api-phase3-lecture"
        stored_questions = [{
            "question": "What does FIFO mean?",
            "options": {"A": "First in first out", "B": "Last in first out", "C": "Random", "D": "Sorted"},
            "answer": "A",
            "explanation": "A queue follows first-in, first-out order.",
        }]
        job = {
            "job_id": "api-phase3-job", "owner_user_id": self.student["id"],
            "lecture_id": lecture_id, "job_type": "quiz_1", "status": "done",
            "stage": "Complete", "progress": 100, "result": {"questions": stored_questions},
            "attempts": 1,
        }
        with mock.patch("storage.generation_jobs.get_generation_job", return_value=job):
            status = api.generation_job_status(job["job_id"], {"id": self.student["id"], "role": "student"})
        returned_question = status["result"]["questions"][0]
        self.assertNotIn("answer", returned_question)
        self.assertNotIn("explanation", returned_question)
        self.assertTrue(status["result"]["quiz_id"])

        with mock.patch.object(api, "require_lecture_access", return_value={"id": lecture_id, "title": "Queues"}):
            result = api.submit_quiz_attempt(
                lecture_id,
                api.QuizAttemptSubmitRequest(
                    quiz_id=status["result"]["quiz_id"],
                    submission_id="api-phase3-submission-01",
                    answers=["A"],
                ),
                {"id": self.student["id"], "role": "student"},
            )
        self.assertEqual(result["score"], 1)
        self.assertEqual(result["total"], 1)


if __name__ == "__main__":
    unittest.main()
