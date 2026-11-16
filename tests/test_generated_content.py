import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from storage.generated_content import (
    documents_fingerprint,
    get_generated_content,
    save_generated_content,
    delete_generated_content,
)


class TestGeneratedContentPersistence(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "study_content.sqlite3")
        self.env_patch = mock.patch.dict(os.environ, {
            "DATABASE_BACKEND": "sqlite",
            "STUDY_CONTENT_DB_PATH": self.db_path,
        })
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_content_persists_and_is_invalidated_when_sources_change(self):
        docs = [SimpleNamespace(page_content="lecture text", metadata={"chunk": 1})]
        source_hash = documents_fingerprint(docs)
        save_generated_content("lecture-1", "summary", source_hash, "# Saved summary")
        self.assertEqual(
            get_generated_content("lecture-1", "summary", source_hash),
            "# Saved summary",
        )
        changed_docs = [SimpleNamespace(page_content="updated lecture text", metadata={"chunk": 1})]
        changed_hash = documents_fingerprint(changed_docs)
        self.assertIsNone(get_generated_content("lecture-1", "summary", changed_hash))

    def test_delete_removes_all_generated_content_for_lecture(self):
        source_hash = "source-hash"
        save_generated_content("lecture-2", "summary", source_hash, "summary")
        save_generated_content("lecture-2", "detailed_notes", source_hash, "notes")
        delete_generated_content("lecture-2")
        self.assertIsNone(get_generated_content("lecture-2", "summary", source_hash))
        self.assertIsNone(get_generated_content("lecture-2", "detailed_notes", source_hash))


if __name__ == "__main__":
    unittest.main()
