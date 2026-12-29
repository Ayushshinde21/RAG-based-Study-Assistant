import os
import threading
import time
import unittest
from unittest import mock

try:
    from langchain_core.documents import Document
    from features import detailed_notes
    HAS_NOTES_RUNTIME = True
except ModuleNotFoundError:
    HAS_NOTES_RUNTIME = False

WRAP_UP = (
    "# Lecture Title\n\n## Overview\nOverview text.\n"
    f"{'---SPLIT---'}\n"
    "## Key Terms\n- **term**: meaning\n\n## Quick Revision Checklist\n- [ ] item\n\n"
    "## Self-Check Questions\n1. Question one?"
)


def _fake_invoke_factory(calls, *, section_text=lambda index: f"## Topic {index}\nNotes for section {index}"):
    """Route fake model replies by the kind of prompt received."""
    def fake_invoke(_llm, prompt, **kwargs):
        calls.append((prompt, kwargs))
        if "--- SECTION SOURCE MATERIAL ---" in prompt:
            index = int(prompt.split("part ", 1)[1].split(" of ", 1)[0])
            return section_text(index)
        if "finishing a study guide" in prompt:
            return WRAP_UP
        return "# Single call notes"
    return fake_invoke


def _sections(calls):
    return [(p, k) for p, k in calls if "--- SECTION SOURCE MATERIAL ---" in p]


def _wrap_ups(calls):
    return [(p, k) for p, k in calls if "finishing a study guide" in p]


@unittest.skipUnless(HAS_NOTES_RUNTIME, "LangChain runtime dependencies are not installed")
class TestDetailedNotesPerformance(unittest.TestCase):
    def test_default_batch_size_is_token_bounded(self):
        docs = [Document(page_content="lecture material")]
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DETAILED_NOTES_BATCH_CHARS", None)
            with mock.patch.object(detailed_notes, "_gemini_selected", return_value=False), \
                 mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=["one batch"]) as build:
                with mock.patch.object(detailed_notes, "get_llm", return_value=object()):
                    with mock.patch.object(detailed_notes, "invoke_with_retry", return_value="# Notes") as invoke:
                        self.assertEqual(detailed_notes.generate_detailed_notes(docs), "# Notes")
            self.assertEqual(build.call_args.args, (docs,))
            self.assertEqual(build.call_args.kwargs["max_chars"], 14_000)
            self.assertEqual(build.call_args.kwargs["output_tokens"], 1_500)
            self.assertEqual(build.call_args.kwargs["task"], "detailed_notes")
            self.assertEqual(invoke.call_args.kwargs["max_output_tokens"], 1_500)

    def test_groq_sections_run_in_bounded_parallelism_and_are_stitched_in_source_order(self):
        docs = [Document(page_content="lecture material")]
        batches = [f"Batch {index}" for index in range(1, 5)]
        state = {"active": 0, "max_active": 0}
        lock = threading.Lock()
        calls = []
        base = _fake_invoke_factory(calls)

        def fake_invoke(llm, prompt, **kwargs):
            if "--- SECTION SOURCE MATERIAL ---" in prompt:
                with lock:
                    state["active"] += 1
                    state["max_active"] = max(state["max_active"], state["active"])
                time.sleep(0.05)
                with lock:
                    state["active"] -= 1
            return base(llm, prompt, **kwargs)

        with mock.patch.dict(os.environ, {"DETAILED_NOTES_BATCH_CHARS": "48000", "GENERATION_MAP_CONCURRENCY": "2"}), \
             mock.patch.object(detailed_notes, "_gemini_selected", return_value=False), \
             mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=batches), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=fake_invoke):
            result = detailed_notes.generate_detailed_notes(docs)

        self.assertEqual(state["max_active"], 2)
        self.assertEqual(len(_sections(calls)), 4)
        self.assertEqual(len(_wrap_ups(calls)), 1)
        # Sections are kept verbatim (not re-summarised) and in lecture order.
        positions = [result.index(f"Notes for section {index}") for index in range(1, 5)]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(result.startswith("# Lecture Title"))
        self.assertTrue(result.rstrip().endswith("1. Question one?"))
        self.assertNotIn("Source section", result)
        self.assertNotIn("---SPLIT---", result)
        # Sections get a much larger output allowance than the old 700-token cap.
        for _, kwargs in _sections(calls):
            self.assertGreater(kwargs["max_output_tokens"], 700)
            self.assertLessEqual(kwargs["max_output_tokens"], 1_200)

    def test_gemini_reads_the_complete_lecture_not_a_top_chunk_selection(self):
        docs = [Document(page_content=f"UNIQUE_MARKER_{index:03d} " + "lecture sentence about a concept. " * 90,
                         metadata={"source_type": "lecture_transcript"}) for index in range(40)]
        calls = []
        with mock.patch.dict(os.environ, {"DETAILED_NOTES_FULL_LECTURE": "1", "DETAILED_NOTES_SEGMENT_CHARS": "24000"}), \
             mock.patch.object(detailed_notes, "_gemini_selected", return_value=True), \
             mock.patch.object(detailed_notes, "prompt_fits_token_budget", return_value=True), \
             mock.patch.object(detailed_notes, "select_detailed_notes_chunks", side_effect=AssertionError("must not select")), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=_fake_invoke_factory(calls)):
            result = detailed_notes.generate_detailed_notes(docs, source_map="MAP_TEXT_SHOULD_NOT_BE_USED")

        sections = _sections(calls)
        self.assertGreater(len(sections), 3)
        joined = "\n".join(prompt for prompt, _ in sections)
        for index in range(40):
            self.assertIn(f"UNIQUE_MARKER_{index:03d}", joined, "every chunk of the lecture must be sent")
        self.assertNotIn("MAP_TEXT_SHOULD_NOT_BE_USED", joined)
        self.assertIn("complete text of this part", sections[0][0])
        for _, kwargs in sections:
            self.assertTrue(1_000 <= kwargs["max_output_tokens"] <= 4_000)
        self.assertEqual(len(_wrap_ups(calls)), 1)
        self.assertTrue(result.startswith("# Lecture Title"))

    def test_groq_section_size_can_be_raised_from_the_environment(self):
        with mock.patch.dict(os.environ, {"DETAILED_NOTES_SECTION_MAX_TOKENS": "2200"}), \
             mock.patch.object(detailed_notes, "get_task_token_budget", return_value=6000), \
             mock.patch.object(detailed_notes, "estimate_input_tokens", return_value=2000):
            self.assertEqual(detailed_notes._groq_section_tokens("prompt"), 2_200)
        with mock.patch.dict(os.environ, {"DETAILED_NOTES_SECTION_MAX_TOKENS": "2200"}), \
             mock.patch.object(detailed_notes, "get_task_token_budget", return_value=6000), \
             mock.patch.object(detailed_notes, "estimate_input_tokens", return_value=4500):
            self.assertEqual(detailed_notes._groq_section_tokens("prompt"), 1_250, "never more than the budget leaves")
        os.environ.pop("DETAILED_NOTES_SECTION_MAX_TOKENS", None)
        with mock.patch.object(detailed_notes, "get_task_token_budget", return_value=6000), \
             mock.patch.object(detailed_notes, "estimate_input_tokens", return_value=2000):
            self.assertEqual(detailed_notes._groq_section_tokens("prompt"), 1_200, "default stays moderate")

    def test_gemini_uses_the_fast_evidence_map_path_by_default(self):
        docs = [Document(page_content="lecture material")]
        calls = []
        with mock.patch.dict(os.environ, {}), \
             mock.patch.object(detailed_notes, "_gemini_selected", return_value=True), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=_fake_invoke_factory(calls)):
            os.environ.pop("DETAILED_NOTES_FULL_LECTURE", None)
            result = detailed_notes.generate_detailed_notes(docs, source_map="THE_SHARED_MAP")
        self.assertEqual(result, "# Single call notes")
        self.assertEqual(len(calls), 1, "one request, not one per part of the lecture")
        self.assertIn("THE_SHARED_MAP", calls[0][0])

    def test_gemini_legacy_map_path_is_kept_when_full_lecture_is_disabled(self):
        docs = [Document(page_content="lecture material")]
        calls = []
        with mock.patch.dict(os.environ, {"DETAILED_NOTES_FULL_LECTURE": "0"}), \
             mock.patch.object(detailed_notes, "_gemini_selected", return_value=True), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=_fake_invoke_factory(calls)):
            result = detailed_notes.generate_detailed_notes(docs, source_map="THE_SHARED_MAP")
        self.assertEqual(result, "# Single call notes")
        self.assertEqual(len(calls), 1)
        self.assertIn("THE_SHARED_MAP", calls[0][0])

    def test_gemini_short_lecture_uses_one_call_over_the_complete_text(self):
        docs = [Document(page_content="Short lecture about stacks.", metadata={"source_type": "lecture_transcript"})]
        calls = []
        with mock.patch.dict(os.environ, {"DETAILED_NOTES_FULL_LECTURE": "1"}), \
             mock.patch.object(detailed_notes, "_gemini_selected", return_value=True), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=_fake_invoke_factory(calls)):
            result = detailed_notes.generate_detailed_notes(docs)
        self.assertEqual(result, "# Single call notes")
        self.assertEqual(len(calls), 1)
        self.assertIn("COMPLETE LECTURE TEXT", calls[0][0])
        self.assertIn("complete lecture text", calls[0][0])
        self.assertEqual(calls[0][1]["max_output_tokens"], 1_500)

    def test_wrap_up_uses_an_outline_when_the_notes_are_too_long_for_one_request(self):
        docs = [Document(page_content="lecture material")]
        long_section = lambda index: f"## Topic {index}\n" + ("Detailed paragraph with **Key Term {0}** explained. ".format(index) * 400)
        calls = []
        with mock.patch.object(detailed_notes, "_gemini_selected", return_value=False), \
             mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=["a", "b", "c"]), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry",
                               side_effect=_fake_invoke_factory(calls, section_text=long_section)):
            detailed_notes.generate_detailed_notes(docs)
        wrap_prompt = _wrap_ups(calls)[0][0]
        self.assertIn("OUTLINE OF THE LECTURE NOTES", wrap_prompt)
        self.assertIn("## Topic 3", wrap_prompt)
        self.assertLess(len(wrap_prompt), 12_000)

    def test_missing_split_marker_still_produces_complete_notes(self):
        docs = [Document(page_content="lecture material")]

        def fake_invoke(_llm, prompt, **kwargs):
            if "--- SECTION SOURCE MATERIAL ---" in prompt:
                return "## Topic\nBody"
            return "## Key Terms\n- **a**: b\n\n## Self-Check Questions\n1. Q?"

        with mock.patch.object(detailed_notes, "_gemini_selected", return_value=False), \
             mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=["a", "b"]), \
             mock.patch.object(detailed_notes, "get_llm", return_value=object()), \
             mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=fake_invoke):
            result = detailed_notes.generate_detailed_notes(docs)
        self.assertTrue(result.startswith("# Detailed Lecture Notes"))
        self.assertIn("## Key Terms", result)
        self.assertLess(result.index("Body"), result.index("## Key Terms"))

    def test_completed_sections_are_checkpointed_and_not_regenerated(self):
        docs = [Document(page_content="lecture material")]
        store, calls = {}, []
        kwargs = dict(checkpoint_get=store.get, checkpoint_set=store.__setitem__)
        patches = (
            mock.patch.object(detailed_notes, "_gemini_selected", return_value=False),
            mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=["a", "b", "c"]),
            mock.patch.object(detailed_notes, "get_llm", return_value=object()),
            mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=_fake_invoke_factory(calls)),
        )
        with patches[0], patches[1], patches[2], patches[3]:
            first = detailed_notes.generate_detailed_notes(docs, **kwargs)
            calls.clear()
            second = detailed_notes.generate_detailed_notes(docs, **kwargs)
        self.assertEqual(first, second)
        self.assertEqual(calls, [], "a finished job must be reproducible from checkpoints alone")

    def test_section_titles_are_demoted_without_touching_code_comments(self):
        text = "# Big title\nText\n```python\n# a comment\nprint(1)\n```\n## Keep"
        cleaned = detailed_notes._demote_h1(text)
        self.assertIn("## Big title", cleaned)
        self.assertIn("\n# a comment\n", cleaned)
        self.assertIn("## Keep", cleaned)

    def test_segments_are_ordered_and_a_tiny_tail_is_folded_into_the_previous_part(self):
        docs = [Document(page_content=f"chunk-{index} " + "x" * 900) for index in range(11)]
        segments = detailed_notes._segment_docs(docs, 5_000)
        self.assertTrue(all(len(segment) > 1_000 for segment in segments))
        joined = "\n".join(segments)
        positions = [joined.index(f"chunk-{index} ") for index in range(11)]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(sum(f"chunk-{i} " in joined for i in range(11)), 11)


if __name__ == "__main__":
    unittest.main()