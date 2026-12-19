import inspect
import unittest

from langchain_core.documents import Document

from core.hybrid_retriever import hybrid_retrieve, reciprocal_rank_fusion
from core.vector_store import build_vector_store


def doc(text):
    return Document(page_content=text)


class TestReciprocalRankFusion(unittest.TestCase):
    def test_doc_in_both_lists_ranks_first(self):
        dense = [doc("a"), doc("shared"), doc("b")]
        bm25 = [doc("c"), doc("shared"), doc("d")]
        merged = reciprocal_rank_fusion(dense, bm25)
        self.assertEqual(merged[0].page_content, "shared")

    def test_duplicates_are_merged(self):
        merged = reciprocal_rank_fusion([doc("x"), doc("y")], [doc("y"), doc("x")])
        self.assertEqual(sorted(d.page_content for d in merged), ["x", "y"])

    def test_identical_text_from_distinct_sources_keeps_both_records(self):
        first = Document(
            page_content="The same definition appears here.",
            metadata={"source": "lecture_a.txt", "chunk_id": 0},
        )
        second = Document(
            page_content="The same definition appears here.",
            metadata={"source": "lecture_b.txt", "chunk_id": 0},
        )

        merged = reciprocal_rank_fusion([first], [second])

        self.assertEqual(len(merged), 2)
        self.assertEqual(
            {item.metadata["source"] for item in merged},
            {"lecture_a.txt", "lecture_b.txt"},
        )

    def test_empty_inputs(self):
        self.assertEqual(reciprocal_rank_fusion([], []), [])

    def test_weighted_fusion_can_prefer_keyword_rankings(self):
        dense = [doc("dense first"), doc("dense second")]
        bm25 = [doc("keyword first"), doc("keyword second")]
        merged = reciprocal_rank_fusion(
            dense, bm25, dense_weight=0.0, bm25_weight=2.0
        )
        self.assertEqual(merged[0].page_content, "keyword first")

    def test_retrieval_fails_open_when_one_channel_fails(self):
        class GoodRetriever:
            def invoke(self, query):
                return [doc("keyword result")]

        class BrokenRetriever:
            def invoke(self, query):
                raise RuntimeError("temporary dense failure")

        results = hybrid_retrieve("query", BrokenRetriever(), GoodRetriever(), top_n=5)
        self.assertEqual([item.page_content for item in results], ["keyword result"])

    def test_retrieval_raises_only_when_both_channels_fail(self):
        class BrokenRetriever:
            def invoke(self, query):
                raise RuntimeError("retriever unavailable")

        with self.assertRaises(RuntimeError):
            hybrid_retrieve("query", BrokenRetriever(), BrokenRetriever(), top_n=5)


class TestVectorStoreSignature(unittest.TestCase):
    def test_build_vector_store_accepts_reset(self):
        # app.py calls build_vector_store(docs, reset=True)
        self.assertIn("reset", inspect.signature(build_vector_store).parameters)


if __name__ == "__main__":
    unittest.main()



class TestHybridMultiQueryRetrieval(unittest.TestCase):
    def test_original_and_normalized_query_rankings_are_fused(self):
        from unittest.mock import patch
        from core.hybrid_retriever import hybrid_retrieve_multi_query

        first = [Document(page_content="first"), Document(page_content="shared")]
        second = [Document(page_content="shared"), Document(page_content="second")]
        with patch(
            "core.hybrid_retriever.hybrid_retrieve",
            side_effect=[first, second],
        ) as search:
            results = hybrid_retrieve_multi_query(
                ["सेल्फ अटेंशन क्या है?", "What is self-attention?"],
                object(),
                object(),
                top_n=5,
            )

        self.assertEqual([doc.page_content for doc in results], ["shared", "first", "second"])
        self.assertEqual(search.call_count, 2)

    def test_single_query_keeps_the_existing_hybrid_path_unchanged(self):
        from unittest.mock import patch
        from core.hybrid_retriever import hybrid_retrieve_multi_query

        expected = [Document(page_content="one")]
        with patch(
            "core.hybrid_retriever.hybrid_retrieve",
            return_value=expected,
        ) as search:
            results = hybrid_retrieve_multi_query(
                ["What is BM25?", " what is bm25? "],
                object(),
                object(),
            )

        self.assertEqual(results, expected)
        search.assert_called_once()
        self.assertEqual(search.call_args.args[0], "What is BM25?")

    def test_one_variant_failure_does_not_discard_other_results(self):
        from unittest.mock import patch
        from core.hybrid_retriever import hybrid_retrieve_multi_query

        expected = [Document(page_content="english evidence")]
        with patch(
            "core.hybrid_retriever.hybrid_retrieve",
            side_effect=[RuntimeError("dense and BM25 unavailable"), expected],
        ):
            results = hybrid_retrieve_multi_query(
                ["हिंदी query", "English query"],
                object(),
                object(),
            )

        self.assertEqual(results, expected)
