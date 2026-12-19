import sys
import types
import unittest
from unittest import mock

from features.chunk_selector import (
    DETAILED_NOTES_TOP_K,
    SUMMARY_TOP_K,
    select_detailed_notes_chunks,
    select_summary_chunks,
)


class FakeDocument:
    def __init__(self, text, metadata=None):
        self.page_content = text
        self.metadata = metadata or {}


def make_docs(count, important_at=None):
    important_at = set(important_at or [])
    docs = []
    for index in range(count):
        if index in important_at:
            text = (
                f"Lecture section {index}. IMPORTANT KEY CONCEPT: "
                "the central definition is defined as the main rule and formula. "
                "Remember this essential process and its equation: x = y + 2."
            )
        else:
            text = (
                f"Lecture section {index}. This is ordinary explanatory material "
                "that introduces background context and continues the discussion."
            )
        docs.append(FakeDocument(text, {"source_type": "lecture_transcript", "chunk_id": index}))
    return docs


class TestImportantChunkSelection(unittest.TestCase):
    def test_summary_uses_fixed_top_50_and_spans_full_lecture(self):
        important_at = set(range(0, 1_000, 20))
        docs = make_docs(1_000, important_at=important_at)
        selected = select_summary_chunks(docs)
        selected_ids = [doc.metadata["chunk_id"] for doc in selected]

        self.assertEqual(SUMMARY_TOP_K, 50)
        self.assertEqual(len(selected), 50)
        self.assertEqual(selected_ids, sorted(selected_ids))
        self.assertLess(selected_ids[0], 20)
        self.assertGreaterEqual(selected_ids[-1], 980)
        self.assertTrue(all(any(start <= index < start + 20 for index in selected_ids) for start in range(0, 1_000, 20)))

    def test_detailed_notes_uses_fixed_top_50_and_spans_full_lecture(self):
        docs = make_docs(1_000, important_at=set(range(0, 1_000, 10)))
        selected = select_detailed_notes_chunks(docs)
        selected_ids = [doc.metadata["chunk_id"] for doc in selected]

        self.assertEqual(DETAILED_NOTES_TOP_K, 50)
        self.assertEqual(len(selected), 50)
        self.assertEqual(selected_ids, sorted(selected_ids))
        self.assertLess(selected_ids[0], 20)
        self.assertGreaterEqual(selected_ids[-1], 980)
        for section in range(10):
            self.assertTrue(any(section * 100 <= index < (section + 1) * 100 for index in selected_ids))

    def test_short_lecture_uses_all_available_chunks(self):
        docs = make_docs(3)
        self.assertEqual(select_summary_chunks(docs), docs)
        self.assertEqual(select_detailed_notes_chunks(docs), docs)

    def test_scrambled_vector_store_rows_are_reordered_by_chunk_index(self):
        docs = make_docs(300, important_at=set(range(0, 300, 6)))
        selected = select_summary_chunks(list(reversed(docs)))
        selected_ids = [doc.metadata["chunk_id"] for doc in selected]

        self.assertEqual(len(selected), 50)
        self.assertEqual(selected_ids, sorted(selected_ids))
        self.assertLess(selected_ids[0], 6)
        self.assertGreaterEqual(selected_ids[-1], 294)

    def test_hindi_definition_phrase_receives_priority(self):
        docs = [
            FakeDocument(f"व्याख्यान भाग {index}. सामान्य चर्चा और पृष्ठभूमि की जानकारी।", {"chunk_id": index})
            for index in range(100)
        ]
        docs[8] = FakeDocument(
            "व्याख्यान भाग 8. महत्वपूर्ण परिभाषा: मुख्य सिद्धांत को इस प्रकार परिभाषित किया जाता है।",
            {"chunk_id": 8},
        )
        selected = select_summary_chunks(docs)
        self.assertIn(8, [doc.metadata["chunk_id"] for doc in selected])

    def test_lecturer_material_keeps_a_reserved_share(self):
        docs = make_docs(90)
        docs.extend(
            FakeDocument(
                f"Lecturer slide {index}. IMPORTANT KEY DEFINITION: core formula and essential principle.",
                {"source_type": "lecturer_material", "chunk_id": index},
            )
            for index in range(10)
        )
        selected = select_summary_chunks(docs)
        self.assertEqual(len(selected), 50)
        self.assertGreaterEqual(
            sum(doc.metadata.get("source_type") == "lecturer_material" for doc in selected),
            1,
        )

    def test_rag_path_uses_dense_bm25_rrf_and_crossencoder_candidates(self):
        docs = make_docs(200, important_at=set(range(0, 200, 4)))

        class FakeVectorStore:
            def __init__(self):
                self.calls = []

            def similarity_search(self, query, k):
                self.calls.append((query, k))
                return docs[-k:]

        class FakeDenseRetriever:
            def __init__(self):
                self.vectorstore = FakeVectorStore()

        class FakeBM25Retriever:
            def __init__(self):
                self.k = 10
                self.calls = []

            def invoke(self, query):
                self.calls.append((query, self.k))
                return docs[:self.k]

        dense = FakeDenseRetriever()
        bm25 = FakeBM25Retriever()

        def fake_rrf(dense_results, bm25_results, **kwargs):
            merged = []
            seen = set()
            for doc in dense_results + bm25_results:
                key = (doc.page_content, doc.metadata.get("chunk_id"))
                if key not in seen:
                    seen.add(key)
                    merged.append(doc)
            return merged

        fake_hybrid_module = types.ModuleType("core.hybrid_retriever")
        fake_hybrid_module.reciprocal_rank_fusion = fake_rrf
        fake_reranker_module = types.ModuleType("core.reranker")
        rerank_calls = []

        def fake_rerank(query, candidates, top_n):
            rerank_calls.append((query, len(candidates), top_n))
            return list(reversed(candidates))[:top_n]

        def fake_rerank_with_scores(query, candidates, top_n):
            rerank_calls.append((query, len(candidates), top_n))
            ranked = list(reversed(candidates))[:top_n]
            return [(float(index), doc) for index, doc in enumerate(ranked)]

        fake_reranker_module.rerank_with_scores = fake_rerank_with_scores
        with mock.patch.dict(sys.modules, {
            "core.hybrid_retriever": fake_hybrid_module,
            "core.reranker": fake_reranker_module,
        }):
            selected = select_summary_chunks(
                docs,
                dense_retriever=dense,
                bm25_retriever=bm25,
            )

        self.assertEqual(len(selected), 50)
        self.assertEqual(len(dense.vectorstore.calls), 2)
        self.assertEqual(len(bm25.calls), 2)
        self.assertTrue(all(k == 100 for _, k in dense.vectorstore.calls))
        self.assertTrue(all(k == 100 for _, k in bm25.calls))
        self.assertEqual(bm25.k, 10)
        self.assertEqual(len(rerank_calls), 1)
        self.assertEqual(rerank_calls[0][1:], (100, 100))


    def test_summary_and_detailed_notes_share_one_rag_ranking(self):
        from features import chunk_selector
        docs = make_docs(250, important_at=set(range(0, 250, 5)))

        class FakeVectorStore:
            def __init__(self):
                self.calls = []

            def similarity_search(self, query, k):
                self.calls.append((query, k))
                return docs[:k]

        class FakeDenseRetriever:
            def __init__(self):
                self.vectorstore = FakeVectorStore()

        class FakeBM25Retriever:
            def __init__(self):
                self.k = 10
                self.calls = []

            def invoke(self, query):
                self.calls.append((query, self.k))
                return docs[-self.k:]

        dense = FakeDenseRetriever()
        bm25 = FakeBM25Retriever()

        def fake_rrf(dense_results, bm25_results, **kwargs):
            return list(dict.fromkeys(dense_results + bm25_results))

        fake_hybrid_module = types.ModuleType("core.hybrid_retriever")
        fake_hybrid_module.reciprocal_rank_fusion = fake_rrf
        fake_reranker_module = types.ModuleType("core.reranker")
        fake_reranker_module.rerank_with_scores = lambda query, candidates, top_n: [
            (float(index), doc) for index, doc in enumerate(list(candidates)[:top_n])
        ]

        chunk_selector._IMPORTANCE_CACHE.clear()
        with mock.patch.dict(sys.modules, {
            "core.hybrid_retriever": fake_hybrid_module,
            "core.reranker": fake_reranker_module,
        }):
            summary = select_summary_chunks(docs, dense_retriever=dense, bm25_retriever=bm25)
            notes = select_detailed_notes_chunks(docs, dense_retriever=dense, bm25_retriever=bm25)

        self.assertEqual(len(summary), 50)
        self.assertEqual(len(notes), 50)
        self.assertEqual(len(dense.vectorstore.calls), 2)
        self.assertEqual(len(bm25.calls), 2)



if __name__ == "__main__":
    unittest.main()
