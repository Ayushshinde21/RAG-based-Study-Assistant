import os
import unittest
from unittest import mock

from langchain_core.documents import Document

from core import reranker


class FakeCrossEncoder:
    def __init__(self, scores):
        self.scores = scores
        self.calls = []

    def predict(self, pairs, show_progress_bar=False):
        self.calls.append((pairs, show_progress_bar))
        return self.scores


class TestReranker(unittest.TestCase):
    def test_sorts_and_applies_explicit_threshold(self):
        docs = [Document(page_content=f"chunk {index}", metadata={"chunk_id": index}) for index in range(3)]
        fake = FakeCrossEncoder([0.10, 0.90, 0.45])
        with mock.patch.object(reranker, "_get_model", return_value=fake):
            result = reranker.rerank("query", docs, top_n=5, min_score=0.40)

        self.assertEqual([doc.page_content for doc in result], ["chunk 1", "chunk 2"])
        self.assertAlmostEqual(result[0].metadata["reranker_score"], 0.90)

    def test_empty_documents_do_not_load_model(self):
        with mock.patch.object(reranker, "_get_model", side_effect=AssertionError("must remain lazy")):
            self.assertEqual(reranker.rerank("query", []), [])

    def test_environment_threshold_is_optional(self):
        with mock.patch.dict(os.environ, {"RERANKER_MIN_SCORE": ""}):
            self.assertIsNone(reranker._configured_threshold())
        with mock.patch.dict(os.environ, {"RERANKER_MIN_SCORE": "0.25"}):
            self.assertEqual(reranker._configured_threshold(), 0.25)

    def test_invalid_threshold_is_rejected(self):
        with mock.patch.dict(os.environ, {"RERANKER_MIN_SCORE": "not-a-number"}):
            with self.assertRaises(ValueError):
                reranker._configured_threshold()


if __name__ == "__main__":
    unittest.main()
