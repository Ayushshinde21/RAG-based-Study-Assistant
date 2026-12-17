import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import api
import auth_store
from storage import activity, classrooms, study_history


class TestStudyHistoryStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(os.environ, {
            "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "study-history.sqlite3"),
            "ADMIN_EMAIL": "",
            "ADMIN_PASSWORD": "",
        })
        self.env_patch.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.student = auth_store.create_user(
            "study-history-student@example.com", "History Student", "history-password-123", "student"
        )
        self.other = auth_store.create_user(
            "study-history-other@example.com", "Other Student", "history-password-123", "student"
        )
        self.faculty = auth_store.create_user(
            "study-history-faculty@example.com", "History Faculty", "history-password-123", "faculty"
        )
        self.classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Study History Class", "subject": "Data Science"}
        )
        invite = classrooms.create_invite(self.classroom["id"], self.faculty["id"])
        classrooms.join_classroom_by_code(self.student["id"], invite["code"])

    def _cleanup(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_saved_materials_are_durable_user_scoped_and_deduplicated(self):
        first = study_history.save_study_material(
            self.student["id"], "lecture-1", "Intro to RAG", "summary", "source-a", "# Summary A"
        )
        duplicate = study_history.save_study_material(
            self.student["id"], "lecture-1", "Intro to RAG", "summary", "source-a", "# Summary A"
        )
        revised = study_history.save_study_material(
            self.student["id"], "lecture-1", "Intro to RAG", "summary", "source-a", "# Summary B"
        )
        notes = study_history.save_study_material(
            self.student["id"], "lecture-1", "Intro to RAG", "detailed_notes", "source-a", "# Notes"
        )
        self.assertEqual(first["id"], duplicate["id"])
        self.assertNotEqual(first["id"], revised["id"])
        self.assertEqual(study_history.get_study_material(self.student["id"], "lecture-1", first["id"])["content"], "# Summary A")
        self.assertIsNone(study_history.get_study_material(self.other["id"], "lecture-1", first["id"]))
        self.assertIsNone(study_history.get_study_material(self.student["id"], "lecture-2", first["id"]))
        summary_items = study_history.list_study_materials(
            self.student["id"], "lecture-1", "summary", current_source_hash="source-a"
        )
        self.assertEqual(len(summary_items), 2)
        self.assertTrue(all(item["is_current"] for item in summary_items))
        self.assertEqual(len(study_history.list_study_materials(self.other["id"], "lecture-1", "summary")), 0)
        self.assertEqual(notes["material_type"], "detailed_notes")

    def test_chat_turns_persist_and_are_user_and_session_scoped(self):
        for index in range(7):
            study_history.save_chat_turn(
                self.student["id"], "lecture-1", "Intro to RAG", "session-one",
                f"turn-{index}", f"Question {index}", f"Answer {index}", [{"text": f"Source {index}"}],
            )
        study_history.save_chat_turn(
            self.student["id"], "lecture-1", "Intro to RAG", "session-two",
            "turn-other", "Other session question", "Other session answer", [],
        )
        turns = study_history.list_chat_turns(
            self.student["id"], "lecture-1", "session-one", limit=5
        )
        self.assertEqual([turn["question"] for turn in turns], [
            "Question 2", "Question 3", "Question 4", "Question 5", "Question 6"
        ])
        self.assertEqual(len(study_history.list_chat_turns(
            self.other["id"], "lecture-1", "session-one"
        )), 0)
        conversations = study_history.list_chat_conversations(self.student["id"], "lecture-1")
        self.assertEqual(len(conversations), 2)
        self.assertEqual(conversations[0]["message_count"], 2)
        self.assertTrue(study_history.conversation_exists(self.student["id"], "lecture-1", "session-one"))
        self.assertFalse(study_history.conversation_exists(self.other["id"], "lecture-1", "session-one"))

    def test_saved_quiz_sessions_and_attempt_reviews_are_user_scoped(self):
        questions = [{
            "question": "What does RAG stand for?",
            "options": {"A": "Retrieval augmented generation", "B": "Random answer generation", "C": "Read and generate", "D": "None"},
            "answer": "A", "explanation": "RAG grounds generation in retrieved context.",
        }]
        session, created = activity.create_or_get_quiz_session(
            "saved-quiz-job", self.student["id"], "lecture-1", questions
        )
        self.assertTrue(created)
        activity.save_quiz_attempt(
            session_id=session["id"], student_user_id=self.student["id"], lecture_id="lecture-1",
            submission_id="saved-quiz-attempt-1", answers=["A"], lecture_title="Intro to RAG",
        )
        sessions = activity.list_student_quiz_sessions(self.student["id"], "lecture-1")
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["question_count"], 1)
        self.assertEqual(sessions[0]["attempt_count"], 1)
        self.assertEqual(float(sessions[0]["latest_score"]), 100.0)
        attempts = activity.list_student_quiz_attempts(self.student["id"], "lecture-1", session["id"])
        self.assertEqual(attempts[0]["result"]["score"], 1)
        self.assertEqual(activity.list_student_quiz_sessions(self.other["id"], "lecture-1"), [])
        self.assertEqual(activity.list_student_quiz_attempts(self.other["id"], "lecture-1", session["id"]), [])


    def test_quiz_session_reuses_same_source_and_question_count_until_refresh(self):
        questions = [{
            "question": "What does RAG stand for?",
            "options": {"A": "Retrieval augmented generation", "B": "Random answer generation", "C": "Read and generate", "D": "None"},
            "answer": "A", "explanation": "Grounded generation.",
        }]
        first, created_first = activity.create_or_get_quiz_session(
            "reuse-quiz-job-1", self.student["id"], "lecture-1", questions,
            source_hash="lecture-version-1",
        )
        reused, created_reused = activity.create_or_get_quiz_session(
            "reuse-quiz-job-2", self.student["id"], "lecture-1", questions,
            source_hash="lecture-version-1",
        )
        refreshed, created_refreshed = activity.create_or_get_quiz_session(
            "reuse-quiz-job-3", self.student["id"], "lecture-1", questions,
            source_hash="lecture-version-1", refresh=True,
        )
        self.assertTrue(created_first)
        self.assertFalse(created_reused)
        self.assertEqual(first["id"], reused["id"])
        self.assertTrue(created_refreshed)
        self.assertNotEqual(first["id"], refreshed["id"])
        self.assertEqual(first["source_hash"], "lecture-version-1")
        self.assertEqual(first["question_count"], 1)


    def test_background_quiz_job_persists_session_before_browser_poll(self):
        from types import SimpleNamespace
        docs = [SimpleNamespace(page_content="lecture content", metadata={"source": "lecture.pdf"})]
        questions = [{
            "question": "What does RAG stand for?",
            "options": {"A": "Retrieval augmented generation", "B": "Random answer generation", "C": "Read and generate", "D": "None"},
            "answer": "A", "explanation": "RAG grounds generation in retrieved context.",
        }]
        completed = {}
        class PartialOutput:
            def reset(self):
                pass
            def flush(self):
                pass
        import storage.generation_jobs as generation_jobs
        fake_vector_store = types.SimpleNamespace(
            get_lecture=lambda _lecture_id: {"id": "lecture-1", "title": "Intro to RAG", "owner_user_id": self.student["id"]}
        )
        fake_quiz_generator = types.SimpleNamespace(generate_quiz=lambda *_args, **_kwargs: questions)
        patches = [
            mock.patch.object(api, "_generation_model_config", return_value={"provider": "groq", "task": "quiz", "model": "test", "reasoning_effort": "low"}),
            mock.patch.object(api, "_generation_job_progress", return_value=lambda *_args: None),
            mock.patch.object(api, "_generation_job_partial", return_value=PartialOutput()),
            mock.patch.object(api, "get_runtime", return_value={"docs": docs}),
            mock.patch.object(api, "get_or_generate_content", return_value=__import__("json").dumps(questions)),
            mock.patch.dict("sys.modules", {
                "core.vector_store": fake_vector_store,
                "features.quiz_generator": fake_quiz_generator,
            }),
            mock.patch.object(generation_jobs, "complete_generation_job", side_effect=lambda job_id, result: completed.update(result=result)),
            mock.patch.object(generation_jobs, "delete_generation_checkpoints"),
            mock.patch.object(generation_jobs, "update_generation_job"),
            mock.patch.object(generation_jobs, "fail_generation_job"),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        api._run_generation_job({
            "job_id": "durable-quiz-job",
            "owner_user_id": self.student["id"],
            "lecture_id": "lecture-1",
            "job_type": "quiz_1",
            "request": {"num_questions": 1, "refresh": False},
            "attempts": 1,
        })
        saved = activity.list_student_quiz_sessions(self.student["id"], "lecture-1")
        self.assertEqual(len(saved), 1)
        self.assertEqual(completed["result"]["quiz_id"], saved[0]["id"])
        self.assertNotIn("answer", completed["result"]["questions"][0])
        self.assertNotIn("explanation", completed["result"]["questions"][0])

    def test_quiz_history_marks_current_version_and_hides_other_users(self):
        questions = [{
            "question": "What does RAG stand for?",
            "options": {"A": "Retrieval augmented generation", "B": "Random answer generation", "C": "Read and generate", "D": "None"},
            "answer": "A", "explanation": "Grounded generation.",
        }]
        session, _ = activity.create_or_get_quiz_session(
            "current-quiz-job", self.student["id"], "lecture-1", questions,
            source_hash="current-lecture-hash",
        )
        docs = [types.SimpleNamespace(page_content="current lecture", metadata={"source": "lecture.pdf"})]
        with mock.patch.object(api, "require_lecture_access", return_value={"id": "lecture-1"}), \
             mock.patch.object(api, "get_runtime", return_value={"docs": docs} ), \
             mock.patch("storage.generated_content.documents_fingerprint", return_value="current-lecture-hash"):
            own = api.list_quiz_history("lecture-1", user=self.student)
            other = api.list_quiz_history("lecture-1", user=self.other)
            opened = api.get_saved_quiz("lecture-1", session["id"], user=self.student)
        self.assertTrue(own["quizzes"][0]["is_current"])
        self.assertEqual(other["quizzes"], [])
        self.assertNotIn("answer", opened["questions"][0])
        self.assertNotIn("explanation", opened["questions"][0])

    def test_chat_history_api_scopes_conversations_to_authenticated_user(self):
        study_history.save_chat_turn(
            self.student["id"], "lecture-1", "Intro to RAG", "student-session",
            "turn-one", "What is RAG?", "RAG retrieves context.", [],
        )
        with mock.patch.object(api, "require_lecture_access", return_value={"id": "lecture-1"}):
            own = api.get_chat_history("lecture-1", "student-session", user=self.student)
            other = api.list_chat_history("lecture-1", user=self.other)
        self.assertEqual(len(own["turns"]), 1)
        self.assertEqual(other["conversations"], [])
        with mock.patch.object(api, "require_lecture_access", return_value={"id": "lecture-1"}):
            with self.assertRaises(api.HTTPException) as caught:
                api.get_chat_history("lecture-1", "student-session", user=self.other)
        self.assertEqual(caught.exception.status_code, 404)

    def test_chat_stream_saves_completed_turn_and_sources(self):
        class FakeEngine:
            def prepare_stream(self, question, preferences=None):
                return iter(["A durable ", "answer."]), [types.SimpleNamespace(page_content="source passage", metadata={"source": "lecture.pdf"})], lambda _answer: None

        lecture = {"id": "lecture-1", "title": "Intro to RAG", "owner_user_id": self.student["id"]}
        with mock.patch.object(api, "require_lecture_access", return_value=lecture), \
             mock.patch.object(api, "enforce_model_request_limit"), \
             mock.patch.object(api, "get_engine", return_value=FakeEngine()):
            response = api.chat(
                "lecture-1",
                api.ChatRequest(question="What is RAG?", session_id="stream-session", turn_id="stream-turn"),
                user=self.student,
            )
        import asyncio
        async def collect_stream():
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk)
            return chunks
        chunks = asyncio.run(collect_stream())
        output = "".join(chunk.decode() if isinstance(chunk, bytes) else str(chunk) for chunk in chunks)
        self.assertIn('"history_saved": true', output)
        turns = study_history.list_chat_turns(self.student["id"], "lecture-1", "stream-session")
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["answer"], "A durable answer.")
        self.assertEqual(turns[0]["sources"][0]["text"], "source passage")

    def test_summary_route_saves_a_user_owned_snapshot(self):
        from types import SimpleNamespace
        docs = [SimpleNamespace(page_content="lecture content", metadata={"source": "lecture.pdf"})]
        lecture = {"id": "lecture-1", "title": "Intro to RAG", "owner_user_id": self.student["id"]}
        fake_summarizer = types.SimpleNamespace(summarize=lambda *_args, **_kwargs: "# Summary")
        with mock.patch.object(api, "require_lecture_access", return_value=lecture), \
             mock.patch.object(api, "get_runtime", return_value={"docs": docs, "dense": None, "bm25": None}), \
             mock.patch.object(api, "get_or_generate_content", return_value="# Saved summary"), \
             mock.patch.object(api, "_record_student_activity", return_value=0), \
             mock.patch.dict("sys.modules", {"features.summarizer": fake_summarizer}):
            result = api.summary("lecture-1", user=self.student)
        self.assertEqual(result["summary"], "# Saved summary")
        items = study_history.list_study_materials(self.student["id"], "lecture-1", "summary")
        self.assertEqual(len(items), 1)
        saved = study_history.get_study_material(self.student["id"], "lecture-1", items[0]["id"])
        self.assertEqual(saved["content"], "# Saved summary")

    def test_saved_material_api_never_returns_another_users_item(self):
        saved = study_history.save_study_material(
            self.student["id"], "lecture-1", "Intro to RAG", "summary", "source-a", "# Private notes"
        )
        with mock.patch.object(api, "require_lecture_access", return_value={"id": "lecture-1"}):
            own = api.get_saved_material("lecture-1", saved["id"], user=self.student)
            with self.assertRaises(api.HTTPException) as caught:
                api.get_saved_material("lecture-1", saved["id"], user=self.other)
        self.assertEqual(own["content"], "# Private notes")
        self.assertEqual(caught.exception.status_code, 404)


class TestChatEngineRestoresHistory(unittest.TestCase):
    def test_engine_hydrates_only_the_requested_user_session(self):
        class FakeMemory:
            def __init__(self):
                self.messages = []
            def add_user_message(self, text):
                self.messages.append(("user", text))
            def add_ai_message(self, text):
                self.messages.append(("assistant", text))

        class FakeEngine:
            def __init__(self, dense, bm25):
                self.memory = FakeMemory()

        with mock.patch.object(api, "get_runtime", return_value={"dense": object(), "bm25": object()}), \
             mock.patch.dict("sys.modules", {"core.rag_engine": types.SimpleNamespace(RAGEngine=FakeEngine)}), \
             mock.patch.object(study_history, "list_chat_turns", return_value=[
                 {"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": "A2"}
             ]):
            api.ENGINES.pop(("history-lecture", 8181, "history-session"), None)
            engine = api.get_engine("history-lecture", "history-session", 8181)
            self.assertEqual(engine.memory.messages, [
                ("user", "Q1"), ("assistant", "A1"), ("user", "Q2"), ("assistant", "A2")
            ])
            api.ENGINES.pop(("history-lecture", 8181, "history-session"), None)


if __name__ == "__main__":
    unittest.main()
