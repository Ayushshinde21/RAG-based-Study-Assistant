import sys
import unittest
from unittest import mock

import api
from fastapi import HTTPException


class FakeVectorStoreModule:
    def __init__(self, delete_error=None):
        self.delete_error = delete_error
        self.deleted_ids = []

    def delete_lecture(self, lecture_id):
        self.deleted_ids.append(lecture_id)
        if self.delete_error:
            raise self.delete_error
        return True


class TestLectureDeletionRoute(unittest.TestCase):
    def setUp(self):
        api.RUNTIME.clear()
        api.SUMMARIES.clear()
        api.DETAILED_NOTES.clear()
        api.ENGINES.clear()
        api.RUNTIME["lecture-123"] = {"docs": []}
        api.SUMMARIES["lecture-123"] = ("hash", "summary")
        api.DETAILED_NOTES["lecture-123"] = ("hash", "notes")
        api.ENGINES[("lecture-123", 7, "default")] = object()
        self.lecture = {
            "id": "lecture-123",
            "collection_name": "lecture-123",
            "owner_user_id": 7,
            "transcript_path": None,
        }
        self.user = {"id": 7, "role": "student"}

    def tearDown(self):
        api.RUNTIME.clear()
        api.SUMMARIES.clear()
        api.DETAILED_NOTES.clear()
        api.ENGINES.clear()

    def test_successful_delete_removes_lecture_caches_and_saved_content(self):
        vector_store = FakeVectorStoreModule()
        with mock.patch.dict(sys.modules, {"core.vector_store": vector_store}), \
             mock.patch.object(api, "require_lecture_access", return_value=self.lecture), \
             mock.patch.object(api, "load_titles", return_value={"lecture-123": "Old title", "keep": "Keep"}), \
             mock.patch.object(api, "save_titles") as save_titles, \
             mock.patch.object(api, "_delete_local_lecture_transcript"), \
             mock.patch("storage.generated_content.delete_generated_content") as delete_content:
            result = api.remove("lecture-123", self.user)

        self.assertEqual(result, {"deleted": "lecture-123"})
        self.assertEqual(vector_store.deleted_ids, ["lecture-123"])
        save_titles.assert_called_once_with({"keep": "Keep"})
        delete_content.assert_called_once_with("lecture-123")
        self.assertNotIn("lecture-123", api.RUNTIME)
        self.assertNotIn("lecture-123", api.SUMMARIES)
        self.assertNotIn("lecture-123", api.DETAILED_NOTES)
        self.assertNotIn(("lecture-123", 7, "default"), api.ENGINES)

    def test_vector_store_failure_is_reported_and_does_not_clear_metadata(self):
        vector_store = FakeVectorStoreModule(delete_error=RuntimeError("vector store unavailable"))
        with mock.patch.dict(sys.modules, {"core.vector_store": vector_store}), \
             mock.patch.object(api, "require_lecture_access", return_value=self.lecture), \
             mock.patch.object(api, "load_titles", return_value={"lecture-123": "Old title"}), \
             mock.patch.object(api, "save_titles") as save_titles, \
             mock.patch("storage.generated_content.delete_generated_content") as delete_content:
            with self.assertRaises(HTTPException) as raised:
                api.remove("lecture-123", self.user)

        self.assertEqual(raised.exception.status_code, 500)
        self.assertIn("could not be deleted", raised.exception.detail.lower())
        save_titles.assert_not_called()
        delete_content.assert_not_called()
        self.assertIn("lecture-123", api.RUNTIME)
        self.assertIn("lecture-123", api.SUMMARIES)
        self.assertIn("lecture-123", api.DETAILED_NOTES)


class TestLectureDeletionFrontend(unittest.TestCase):
    def test_chroma_delete_does_not_load_embedding_model_or_hide_errors(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parents[1] / "core" / "vector_store.py").read_text(encoding="utf-8")
        delete_block = source.split("def delete_collection(", 1)[1].split("def build_vector_store(", 1)[0]
        self.assertIn("embedding_function=None", delete_block)
        self.assertNotIn("get_embeddings()", delete_block)
        self.assertNotIn("except Exception", delete_block)

    def test_delete_click_uses_nearest_action_and_sends_delete_without_json_body(self):
        from pathlib import Path

        script = (Path(__file__).resolve().parents[1] / "frontend" / "script.js").read_text(encoding="utf-8")
        self.assertIn('e.target.closest?.("[data-ren], [data-del]")', script)
        self.assertIn('api("/lectures/" + encodeURIComponent(del), { method: "DELETE" })', script)
        self.assertIn('toast("Lecture deleted successfully")', script)


if __name__ == "__main__":
    unittest.main()
