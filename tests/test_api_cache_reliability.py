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

    def test_structured_status_code_is_used(self):
        class HttpFailure(Exception):
            status_code = 401
        self.assertIn("rejected the request", api.friendly_error(HttpFailure("request failed")))

    def test_generic_forbidden_status_is_not_misreported_as_video_download(self):
        class HttpFailure(Exception):
            status_code = 403
        message = api.friendly_error(HttpFailure("request failed"))
        self.assertIn("refused access", message.lower())
        self.assertNotIn("download", message.lower())


if __name__ == "__main__":
    unittest.main()
