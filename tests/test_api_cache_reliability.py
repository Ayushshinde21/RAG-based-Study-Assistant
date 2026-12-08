import unittest
from unittest import mock

try:
    import api
    HAS_API_RUNTIME = True
except ModuleNotFoundError:
    HAS_API_RUNTIME = False


@unittest.skipUnless(HAS_API_RUNTIME, "API dependencies are not installed")
class TestApiCacheReliability(unittest.TestCase):
    def setUp(self):
        self.runtime_original = api.MAX_RUNTIME_LECTURES
        self.runtime_cache = api.RUNTIME.copy()
        self.api_summaries = api.SUMMARIES.copy()
        self.api_notes = api.DETAILED_NOTES.copy()
        self.engines = api.ENGINES.copy()
        api.RUNTIME.clear()
        api.ENGINES.clear()
        api.SUMMARIES.clear()
        api.DETAILED_NOTES.clear()
        api.MAX_RUNTIME_LECTURES = 2

    def tearDown(self):
        api.RUNTIME.clear()
        api.RUNTIME.update(self.runtime_cache)
        api.SUMMARIES.clear()
        api.SUMMARIES.update(self.api_summaries)
        api.DETAILED_NOTES.clear()
        api.DETAILED_NOTES.update(self.api_notes)
        api.ENGINES.clear()
        api.ENGINES.update(self.engines)
        api.MAX_RUNTIME_LECTURES = self.runtime_original

    def test_runtime_cache_evicts_least_recently_used_lecture(self):
        api.cache_runtime("lecture-a", {"docs": ["a"]})
        api.cache_runtime("lecture-b", {"docs": ["b"]})
        api.ENGINES[("lecture-b", 7, "session-1")] = object()
        with api.RUNTIME_LOCK:
            api.RUNTIME.move_to_end("lecture-a")
        api.cache_runtime("lecture-c", {"docs": ["c"]})
        self.assertEqual(list(api.RUNTIME.keys()), ["lecture-a", "lecture-c"])
        self.assertNotIn(("lecture-b", 7, "session-1"), api.ENGINES)

    def test_generated_content_is_reused_from_persistent_cache(self):
        import os
        import tempfile
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "generated.sqlite3")
            with mock.patch.dict(os.environ, {
                "DATABASE_BACKEND": "sqlite",
                "STUDY_CONTENT_DB_PATH": db_path,
            }):
                api.SUMMARIES.pop("cache-test-lecture", None)
                docs = [SimpleNamespace(page_content="source", metadata={"chunk": 1})]
                generator = mock.Mock(return_value="# generated")
                self.assertEqual(api.get_or_generate_content(
                    "cache-test-lecture", "summary", docs, generator
                ), "# generated")
                api.SUMMARIES.pop("cache-test-lecture", None)
                self.assertEqual(api.get_or_generate_content(
                    "cache-test-lecture", "summary", docs, generator
                ), "# generated")
                generator.assert_called_once_with(docs)

    def test_unstructured_numbers_do_not_trigger_http_status_messages(self):
        for message in ("job 4032 failed", "model run 4010 failed", "record 4299 failed"):
            with self.subTest(message=message):
                result = api.friendly_error(RuntimeError(message))
                self.assertIn("unexpected processing error", result.lower())

    def test_parallel_requests_share_one_generation_result(self):
        import os
        import tempfile
        import threading
        import time
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.dict(os.environ, {
                "DATABASE_BACKEND": "sqlite",
                "STUDY_CONTENT_DB_PATH": os.path.join(temp_dir, "generated.sqlite3"),
                "GROQ_MODEL": "openai/gpt-oss-120b",
            }):
                lecture_id = "single-flight-cache-test"
                api.SUMMARIES.pop(lecture_id, None)
                docs = [SimpleNamespace(page_content="source", metadata={"chunk": 1})]
                generator_calls = []
                results = []
                start = threading.Barrier(2)

                def generator(_docs):
                    generator_calls.append("called")
                    time.sleep(0.05)
                    return "# one result"

                def worker():
                    start.wait()
                    results.append(api.get_or_generate_content(
                        lecture_id, "summary", docs, generator
                    ))

                threads = [threading.Thread(target=worker) for _ in range(2)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=2)

                self.assertEqual(results, ["# one result", "# one result"])
                self.assertEqual(len(generator_calls), 1)

    def test_quiz_cache_does_not_overwrite_summary_memory_cache(self):
        import os
        import tempfile
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.dict(os.environ, {
                "DATABASE_BACKEND": "sqlite",
                "STUDY_CONTENT_DB_PATH": os.path.join(temp_dir, "generated.sqlite3"),
                "GROQ_MODEL": "openai/gpt-oss-120b",
            }):
                lecture_id = "quiz-cache-test"
                docs = [SimpleNamespace(page_content="source", metadata={"chunk": 1})]
                summary = api.get_or_generate_content(
                    lecture_id, "summary", docs, lambda _docs: "# Summary"
                )
                quiz = api.get_or_generate_content(
                    lecture_id, "quiz_5", docs, lambda _docs: "[{}]"
                )
                self.assertEqual(summary, "# Summary")
                self.assertEqual(quiz, "[{}]")
                self.assertEqual(api._get_cached_generated(
                    api.SUMMARIES, lecture_id,
                    api.SUMMARIES[lecture_id][0],
                ), "# Summary")

    def test_structured_unauthorized_status_explains_groq_key_fix(self):
        class HttpFailure(Exception):
            status_code = 401
        message = api.friendly_error(HttpFailure("request failed"))
        self.assertIn("GROQ_API_KEY", message)
        self.assertIn("active Groq API key", message)

    def test_missing_groq_key_has_a_distinct_message(self):
        message = api.friendly_error(ValueError("GROQ_API_KEY is missing"))
        self.assertIn("not configured", message)

    def test_bad_model_configuration_has_a_distinct_message(self):
        class HttpFailure(Exception):
            status_code = 400
        message = api.friendly_error(HttpFailure("bad request"))
        self.assertIn("GROQ_MODEL", message)

    def test_token_budget_error_explains_that_safe_splitting_was_attempted(self):
        class TokenBudgetError(RuntimeError):
            pass

        message = api.friendly_error(TokenBudgetError("request exceeded token budget"))
        self.assertIn("safe context splitting", message)
        self.assertIn("lecture source is unchanged", message)

    def test_daily_token_budget_is_not_reported_as_an_oversized_prompt(self):
        class TokenBudgetError(RuntimeError):
            pass

        message = api.friendly_error(TokenBudgetError("daily Groq token safety budget reached"))
        self.assertIn("daily Groq token safety budget", message)
        self.assertIn("daily token window", message)

    def test_generic_forbidden_status_is_not_misreported_as_video_download(self):
        class HttpFailure(Exception):
            status_code = 403
        message = api.friendly_error(HttpFailure("request failed"))
        self.assertIn("refused access", message.lower())
        self.assertNotIn("download", message.lower())


if __name__ == "__main__":
    unittest.main()
