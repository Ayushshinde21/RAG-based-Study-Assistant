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


@unittest.skipUnless(HAS_NOTES_RUNTIME, "LangChain runtime dependencies are not installed")
class TestDetailedNotesPerformance(unittest.TestCase):
    def test_default_batch_size_is_token_bounded(self):
        docs = [Document(page_content="lecture material")]
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DETAILED_NOTES_BATCH_CHARS", None)
            with mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=["one batch"]) as build:
                with mock.patch.object(detailed_notes, "get_llm", return_value=object()):
                    with mock.patch.object(detailed_notes, "invoke_with_retry", return_value="# Notes") as invoke:
                        self.assertEqual(detailed_notes.generate_detailed_notes(docs), "# Notes")
            self.assertEqual(build.call_args.args, (docs,))
            self.assertEqual(build.call_args.kwargs["max_chars"], 14_000)
            self.assertEqual(build.call_args.kwargs["output_tokens"], 1_500)
            self.assertEqual(build.call_args.kwargs["task"], "detailed_notes")
            self.assertEqual(invoke.call_args.kwargs["max_output_tokens"], 1_500)

    def test_sections_generate_with_bounded_parallelism_and_merge_in_source_order(self):
        docs = [Document(page_content="lecture material")]
        batches = [f"Batch {index}" for index in range(1, 5)]
        active = 0
        max_active = 0
        active_lock = threading.Lock()
        merge_prompts = []

        def fake_invoke(_llm, prompt, **kwargs):
            nonlocal active, max_active
            if "--- SECTION SOURCE MATERIAL ---" not in prompt:
                merge_prompts.append(prompt)
                return "# Final detailed notes"

            section = next(index for index, batch in enumerate(batches, 1) if batch in prompt)
            with active_lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with active_lock:
                active -= 1
            self.assertEqual(kwargs["max_output_tokens"], 700)
            return f"Notes for section {section}"

        with mock.patch.dict(os.environ, {"DETAILED_NOTES_BATCH_CHARS": "48000", "GENERATION_MAP_CONCURRENCY": "2"}):
            with mock.patch.object(detailed_notes, "build_token_bounded_batches", return_value=batches):
                with mock.patch.object(detailed_notes, "get_llm", return_value=object()):
                    with mock.patch.object(detailed_notes, "invoke_with_retry", side_effect=fake_invoke):
                        result = detailed_notes.generate_detailed_notes(docs)

        self.assertEqual(result, "# Final detailed notes")
        self.assertEqual(max_active, 2)
        self.assertEqual(len(merge_prompts), 1)
        ordered_positions = [merge_prompts[0].index(f"Notes for section {index}") for index in range(1, 5)]
        self.assertEqual(ordered_positions, sorted(ordered_positions))


if __name__ == "__main__":
    unittest.main()
