import unittest
from unittest import mock

from core.rag_engine import NOT_FOUND_ANSWER, RAGEngine


class FakeMemory:
    def __init__(self):
        self.messages = []
        self.saved = []

    def add_user_message(self, content):
        self.saved.append(("student", content))

    def add_ai_message(self, content):
        self.saved.append(("assistant", content))


class TestRAGRetrievalFlow(unittest.TestCase):
    def setUp(self):
        self.engine = RAGEngine.__new__(RAGEngine)
        self.engine.dense_retriever = object()
        self.engine.bm25_retriever = object()
        self.engine.memory = FakeMemory()
        self.engine.llm = object()

    def test_empty_retrieval_skips_llm_and_returns_grounded_fallback(self):
        with mock.patch("core.hybrid_retriever.hybrid_retrieve", return_value=[]), \
             mock.patch("core.reranker.rerank", return_value=[]), \
             mock.patch.object(self.engine, "_invoke_with_retry", side_effect=AssertionError("LLM must not run")):
            answer, sources = self.engine.answer_with_sources("What is not in this lecture?")

        self.assertEqual(answer, NOT_FOUND_ANSWER)
        self.assertEqual(sources, [])
        self.assertEqual(self.engine.memory.saved[-1], ("assistant", NOT_FOUND_ANSWER))

    def test_streaming_empty_retrieval_skips_llm_and_saves_fallback(self):
        with mock.patch("core.hybrid_retriever.hybrid_retrieve", return_value=[]), \
             mock.patch("core.reranker.rerank", return_value=[]):
            stream, sources, save = self.engine.prepare_stream("What is not in this lecture?")
            generated = "".join(stream)
            save(generated)

        self.assertEqual(generated, NOT_FOUND_ANSWER)
        self.assertEqual(sources, [])
        self.assertEqual(self.engine.memory.saved[-1], ("assistant", NOT_FOUND_ANSWER))


if __name__ == "__main__":
    unittest.main()
