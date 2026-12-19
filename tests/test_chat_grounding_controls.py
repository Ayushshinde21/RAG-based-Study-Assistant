import unittest

from core.rag_engine import (
    audit_chat_citations,
    build_prompt,
    filter_chat_citation_stream,
    sanitize_chat_citations,
)


class TestChatGroundingControls(unittest.TestCase):
    def test_prompt_requires_claim_level_source_citations(self):
        prompt = build_prompt("Explain the procedure", [], "")
        self.assertIn("Cite every substantive lecture-specific factual sentence", prompt)
        self.assertIn("Use only labels from 1 through the number of supplied excerpts", prompt)

    def test_prompt_disallows_unstated_mechanisms_and_examples(self):
        prompt = build_prompt("Why does the procedure work?", [], "")
        self.assertIn("Do not invent a psychological, neurological, technical, or causal mechanism", prompt)
        self.assertIn("Do not add plausible but unmentioned steps, examples, or extra stages", prompt)
        self.assertIn("do not turn rhetorical wording into a universal scientific fact", prompt)

    def test_prompt_discourages_repeated_claims(self):
        prompt = build_prompt("Explain hesitation", [], "")
        self.assertIn("Avoid repeating the same claim", prompt)


    def test_prompt_defines_exact_mapping_between_prompt_labels_and_sources(self):
        prompt = build_prompt("Explain the procedure", [], "")
        self.assertIn("Prompt label [Chunk 1] means the first excerpt", prompt)
        self.assertIn("immediately with the supplied prompt label", prompt)
        self.assertIn("Do not cite a passage merely because it shares the topic", prompt)

    def test_citation_audit_counts_claim_level_coverage(self):
        answer = """## Direct answer
The speaker says action kills overthinking [Chunk 1].
Hesitation delays action.
The procedure uses a countdown [Chunk 2].
"""
        audit = audit_chat_citations(answer, 2)
        self.assertEqual(audit["total_claims"], 3)
        self.assertEqual(audit["cited_claims"], 2)
        self.assertEqual(audit["uncited_claims"], 1)
        self.assertAlmostEqual(audit["coverage"], 2 / 3)

    def test_citation_audit_reports_out_of_range_labels(self):
        audit = audit_chat_citations("Supported claim [Chunk 1]. Wrong label [Chunk 4].", 2)
        self.assertEqual(audit["invalid_citations"], [4])
        self.assertEqual(audit["uncited_claims"], 1)

    def test_citation_audit_ignores_headings_and_code_blocks(self):
        answer = """## Explanation
```python
print('no citation required')
```
The lecture gives this step [Chunk 1].
"""
        audit = audit_chat_citations(answer, 1)
        self.assertEqual(audit["total_claims"], 1)
        self.assertEqual(audit["uncited_claims"], 0)

    def test_valid_chunk_citations_are_preserved(self):
        answer = "Action supports change [Chunk 1]. The countdown is shown [Chunk 3]."
        self.assertEqual(sanitize_chat_citations(answer, 3), answer)

    def test_invalid_or_nonpositive_chunk_citations_are_removed(self):
        answer = "Claim [Chunk 1]. Wrong [Chunk 7]. Also wrong [Chunk 0]."
        self.assertEqual(
            sanitize_chat_citations(answer, 2),
            "Claim [Chunk 1]. Wrong . Also wrong .",
        )

    def test_stream_filter_handles_citation_split_across_tokens(self):
        tokens = ["Supported statement [Chu", "nk 1]. Unsupported ref [Chunk ", "9]. End."]
        self.assertEqual(
            "".join(filter_chat_citation_stream(tokens, 2)),
            "Supported statement [Chunk 1]. Unsupported ref . End.",
        )

    def test_stream_filter_preserves_text_and_whitespace(self):
        tokens = ["First line.\n", "Second line [Chunk 2].  ", "Done."]
        self.assertEqual("".join(filter_chat_citation_stream(tokens, 2)), "".join(tokens))


if __name__ == "__main__":
    unittest.main()
