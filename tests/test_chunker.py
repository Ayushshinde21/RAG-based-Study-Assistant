import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.chunker import chunk_fixed, chunk_semantic, chunk_text


class TestChunkFixed(unittest.TestCase):
    def test_short_text_single_chunk(self):
        text = "This is a short sentence about linear algebra."
        docs = chunk_fixed(text, source="test.txt", chunk_size=500, overlap=50)
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].page_content, text)
        self.assertEqual(docs[0].metadata["source"], "test.txt")
        self.assertEqual(docs[0].metadata["method"], "fixed")

    def test_long_text_multiple_chunks_with_sequential_ids(self):
        text = "A matrix is a rectangular array of numbers. " * 100
        docs = chunk_fixed(text, source="lecture.txt", chunk_size=500, overlap=50)
        self.assertGreater(len(docs), 1)
        chunk_ids = [doc.metadata["chunk_id"] for doc in docs]
        self.assertEqual(chunk_ids, list(range(len(docs))))

    def test_no_empty_chunks(self):
        text = "Word. " * 300
        docs = chunk_fixed(text, chunk_size=500, overlap=50)
        self.assertTrue(all(doc.page_content.strip() for doc in docs))

    def test_chunks_respect_maximum_size(self):
        text = "A complete sentence about data science. " * 100
        docs = chunk_fixed(text, chunk_size=240, overlap=40)
        self.assertTrue(all(len(doc.page_content) <= 240 for doc in docs))

    def test_sentence_boundaries_are_preferred(self):
        sentences = [f"Sentence number {index} explains one complete idea." for index in range(30)]
        docs = chunk_fixed(" ".join(sentences), chunk_size=220, overlap=35)
        self.assertGreater(len(docs), 1)
        for doc in docs[:-1]:
            self.assertTrue(
                doc.page_content.endswith((".", "!", "?")),
                msg=f"Chunk ended mid-sentence: {doc.page_content[-35:]}",
            )

    def test_hindi_sentence_boundaries_are_supported(self):
        sentences = [f"यह वाक्य संख्या {index} एक पूरा विचार समझाता है।" for index in range(30)]
        docs = chunk_fixed(" ".join(sentences), chunk_size=220, overlap=30)
        self.assertGreater(len(docs), 1)
        for doc in docs[:-1]:
            self.assertTrue(doc.page_content.endswith("।"))

    def test_overlap_repeats_context_without_losing_sequential_ids(self):
        sentences = [f"Topic sentence {index} contains useful context." for index in range(35)]
        docs = chunk_fixed(" ".join(sentences), chunk_size=230, overlap=55)
        self.assertGreater(len(docs), 1)
        shared_context_found = any(
            sentence in left.page_content and sentence in right.page_content
            for left, right in zip(docs, docs[1:])
            for sentence in sentences
        )
        self.assertTrue(shared_context_found)
        self.assertEqual(
            [doc.metadata["chunk_id"] for doc in docs],
            list(range(len(docs))),
        )

    def test_configured_overlap_metadata_uses_resolved_value(self):
        with patch.dict(os.environ, {"RAG_FIXED_CHUNK_SIZE": "300", "RAG_FIXED_CHUNK_OVERLAP": "45"}):
            docs = chunk_fixed("Example sentence. " * 80)
        self.assertEqual(docs[0].metadata["chunk_size"], 300)
        self.assertEqual(docs[0].metadata["chunk_overlap"], 45)

    def test_page_and_slide_metadata_are_preserved(self):
        text = (
            "[Page 2]\n" + "Page content is useful. " * 25
            + "\n[Slide 7]\n" + "Slide content is useful. " * 25
        )
        docs = chunk_fixed(text, chunk_size=250, overlap=40)
        page_docs = [doc for doc in docs if doc.metadata.get("page_number") == 2]
        slide_docs = [doc for doc in docs if doc.metadata.get("slide_number") == 7]
        self.assertTrue(page_docs)
        self.assertTrue(slide_docs)
        self.assertTrue(all("slide_number" not in doc.metadata for doc in page_docs))
        self.assertTrue(all("page_number" not in doc.metadata for doc in slide_docs))

    def test_timestamp_metadata_is_preserved(self):
        text = "[1:37] The lecturer introduces the first concept. " * 30
        docs = chunk_fixed(text, chunk_size=240, overlap=40)
        self.assertEqual(docs[0].metadata["start_time_str"], "1:37")


class TestChunkText(unittest.TestCase):
    def test_empty_text_raises(self):
        with self.assertRaises(ValueError):
            chunk_text("   ", method="fixed")

    def test_unknown_method_raises(self):
        with self.assertRaises(ValueError):
            chunk_text("Some text here.", method="not_a_real_method")

    def test_fixed_method_delegates_to_chunk_fixed(self):
        text = "Vectors and matrices. " * 50
        docs = chunk_text(text, source="x.txt", method="fixed")
        self.assertGreaterEqual(len(docs), 1)
        self.assertEqual(docs[0].metadata["method"], "fixed")


class TestChunkSemantic(unittest.TestCase):
    def test_semantic_chunks_are_capped_and_keep_page_slide_locations(self):
        experimental_package = types.ModuleType("langchain_experimental")
        experimental_splitter = types.ModuleType("langchain_experimental.text_splitter")

        class FakeSemanticChunker:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def split_text(self, text):
                return [text]

        experimental_splitter.SemanticChunker = FakeSemanticChunker
        vector_store = types.ModuleType("core.vector_store")
        vector_store.get_embeddings = lambda: object()

        text = (
            "[Page 3]\n" + "Page sentence preserves semantic content. " * 35
            + "\n[Slide 8]\n" + "Slide sentence preserves semantic content. " * 35
        )
        modules = {
            "langchain_experimental": experimental_package,
            "langchain_experimental.text_splitter": experimental_splitter,
            "core.vector_store": vector_store,
        }
        with patch.dict(sys.modules, modules), patch.dict(
            os.environ,
            {"RAG_SEMANTIC_MAX_CHUNK_SIZE": "240", "RAG_SEMANTIC_CHUNK_OVERLAP": "40"},
        ):
            docs = chunk_semantic(text, source="slides.txt")

        self.assertGreater(len(docs), 2)
        self.assertTrue(all(len(doc.page_content) <= 240 for doc in docs))
        self.assertTrue(all(doc.metadata["method"] == "semantic" for doc in docs))
        self.assertTrue(any(doc.metadata.get("page_number") == 3 for doc in docs))
        self.assertTrue(any(doc.metadata.get("slide_number") == 8 for doc in docs))
        self.assertEqual(
            [doc.metadata["chunk_id"] for doc in docs],
            list(range(len(docs))),
        )


if __name__ == "__main__":
    unittest.main()
