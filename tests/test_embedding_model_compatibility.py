import unittest

from langchain_core.documents import Document

from core.vector_store import LEGACY_EMBEDDING_MODEL, embedding_model_for_documents


class TestEmbeddingModelCompatibility(unittest.TestCase):
    def test_untagged_existing_index_uses_legacy_embedding_model(self):
        docs = [Document(page_content="legacy chunk", metadata={"chunk_id": 0})]
        self.assertEqual(embedding_model_for_documents(docs), LEGACY_EMBEDDING_MODEL)

    def test_tagged_index_uses_recorded_embedding_model(self):
        docs = [
            Document(
                page_content="multilingual chunk",
                metadata={"embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"},
            )
        ]
        self.assertEqual(
            embedding_model_for_documents(docs),
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        )

    def test_mixed_embedding_models_are_rejected(self):
        docs = [
            Document(page_content="old", metadata={"embedding_model": "all-MiniLM-L6-v2"}),
            Document(page_content="new", metadata={"embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"}),
        ]
        with self.assertRaisesRegex(RuntimeError, "mixed or missing"):
            embedding_model_for_documents(docs)

    def test_tagged_and_untagged_chunks_are_rejected(self):
        docs = [
            Document(page_content="tagged", metadata={"embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"}),
            Document(page_content="untagged", metadata={"chunk_id": 1}),
        ]
        with self.assertRaisesRegex(RuntimeError, "mixed or missing"):
            embedding_model_for_documents(docs)


if __name__ == "__main__":
    unittest.main()
