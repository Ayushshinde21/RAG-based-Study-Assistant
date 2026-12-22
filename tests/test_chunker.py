"""Tests for core/chunker.py — fixed-size chunking (no embedding model needed,
unlike chunk_semantic, so these run without downloading anything)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.chunker import chunk_fixed, chunk_text, clean_transcript, load_transcript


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
        chunk_ids = [d.metadata["chunk_id"] for d in docs]
        self.assertEqual(chunk_ids, list(range(len(docs))))

    def test_no_empty_chunks(self):
        text = "Word. " * 300
        docs = chunk_fixed(text, chunk_size=500, overlap=50)
        self.assertTrue(all(d.page_content.strip() for d in docs))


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


class TestCleanTranscript(unittest.TestCase):
    def test_rolling_captions_are_merged_and_timestamps_thinned(self):
        raw = (
            "[0:01] There has never been a better time to be\n"
            "[0:01] There has never been a better time to be a software [music] engineer. I know\n"
            "[0:02] a software [music] engineer. I know\n"
            "[0:02] a software [music] engineer. I know everyone is scared about the whole AI\n"
            "[0:04] everyone is scared about the whole AI\n"
        )
        cleaned = clean_transcript(raw)
        self.assertEqual(
            cleaned,
            "[0:01] There has never been a better time to be a software engineer. "
            "I know everyone is scared about the whole AI",
        )

    def test_noise_tags_and_fillers_are_removed(self):
        cleaned = clean_transcript("[0:01] Well [Music] um, the model uh learns [applause] fast.")
        self.assertNotIn("Music", cleaned)
        self.assertNotIn("applause", cleaned)
        self.assertNotIn(" um", cleaned)
        self.assertIn("the model learns fast.", cleaned)

    def test_short_legitimate_repeats_are_kept(self):
        self.assertEqual(clean_transcript("[0:01] yes yes\n[0:02] yes yes"), "[0:01] yes yes yes yes")

    def test_a_timestamp_is_kept_roughly_every_twenty_seconds(self):
        raw = "\n".join(f"[0:{second:02d}] sentence number {second} is here now." for second in range(0, 60, 5))
        stamps = [line.split("]")[0] for line in clean_transcript(raw).split("\n")]
        self.assertEqual(stamps, ["[0:00", "[0:20", "[0:40"])

    def test_whisper_loops_collapse_to_one_copy(self):
        loop = "I will do it tomorrow. " * 25
        cleaned = clean_transcript(f"[0:01] Before the loop. {loop}\n[0:40] Let's move on to the next topic.")
        self.assertEqual(cleaned.count("I will do it tomorrow."), 1)
        self.assertIn("Before the loop.", cleaned)
        self.assertIn("[0:40] Let's move on to the next topic.", cleaned)

    def test_two_repeats_are_emphasis_not_a_loop(self):
        self.assertEqual(clean_transcript("[0:01] Yes. Yes. Next point.").count("Yes."), 2)

    def test_repeating_sentence_cycles_and_loops_across_paragraphs_collapse(self):
        cycle = clean_transcript("[0:01] A b c. D e f. A b c. D e f. A b c. D e f. End here.")
        self.assertEqual(cycle, "[0:01] A b c. D e f. End here.")
        split = clean_transcript(
            "[0:01] Intro text. Same line here.\n[0:30] Same line here. Same line here. Same line here.\n[0:50] Moving on now."
        )
        self.assertEqual(split.count("Same line here."), 1)

    def test_loop_detection_ignores_case_and_punctuation_and_handles_hindi(self):
        self.assertEqual(clean_transcript("[0:01] Hello there. hello there! HELLO THERE. Bye.").lower().count("hello there"), 1)
        self.assertEqual(clean_transcript("[0:01] " + "\u092f\u0939 \u0920\u0940\u0915 \u0939\u0948\u0964 " * 3).count("\u0920\u0940\u0915"), 1)

    def test_text_without_timestamps_is_cleaned_line_by_line(self):
        self.assertEqual(clean_transcript("Plain line.\nPlain line.\nPlain line.\nOther."), "Plain line.\nOther.")

    def test_empty_and_tiny_inputs_are_safe(self):
        self.assertEqual(clean_transcript(""), "")
        self.assertEqual(clean_transcript("[0:01] Hi."), "[0:01] Hi.")

    def test_load_transcript_cleans_and_can_be_switched_off(self):
        import os
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "lecture.txt"
            path.write_text("[0:01] Same. Same. Same. Then more text here.\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"CLEAN_TRANSCRIPTS": "1"}):
                self.assertEqual(load_transcript(str(path)).count("Same."), 1)
            with mock.patch.dict(os.environ, {"CLEAN_TRANSCRIPTS": "0"}):
                self.assertEqual(load_transcript(str(path)).count("Same."), 3)


if __name__ == "__main__":
    unittest.main()