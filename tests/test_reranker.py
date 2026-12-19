import os
import unittest
from unittest.mock import patch

from langchain_core.documents import Document

from core.reranker import rerank, rerank_with_scores, warmup_reranker


class FakeModel:
    def predict(self, pairs, **kwargs):
        return [0.1, 2.5, -1.0][:len(pairs)]


class TestReranker(unittest.TestCase):
    def setUp(self):
        self.docs = [
            Document(page_content="low relevance"),
            Document(page_content="high relevance"),
            Document(page_content="irrelevant"),
        ]

    def test_reranks_by_cross_encoder_score(self):
        with patch("core.reranker._get_model", return_value=FakeModel()):
            ranked = rerank("query", self.docs, top_n=2)
        self.assertEqual([doc.page_content for doc in ranked], ["high relevance", "low relevance"])

    def test_optional_score_floor_filters_weak_results(self):
        with patch.dict(os.environ, {"RERANKER_MIN_SCORE": "0"}), \
             patch("core.reranker._get_model", return_value=FakeModel()):
            ranked = rerank_with_scores("query", self.docs, top_n=5)
        self.assertEqual([doc.page_content for _, doc in ranked], ["high relevance", "low relevance"])

    def test_no_threshold_is_disabled_by_default(self):
        with patch.dict(os.environ, {"RERANKER_MIN_SCORE": ""}), \
             patch("core.reranker._get_model", return_value=FakeModel()):
            ranked = rerank_with_scores("query", self.docs, top_n=5)
        self.assertEqual(len(ranked), 3)

    def test_model_failure_preserves_hybrid_order(self):
        with patch("core.reranker._get_model", side_effect=RuntimeError("model unavailable")):
            ranked = rerank("query", self.docs, top_n=2)
        self.assertEqual([doc.page_content for doc in ranked], ["low relevance", "high relevance"])

    def test_warmup_failure_never_breaks_indexing(self):
        with patch("core.reranker._get_model", side_effect=RuntimeError("model unavailable")):
            self.assertFalse(warmup_reranker())


if __name__ == "__main__":
    unittest.main()
