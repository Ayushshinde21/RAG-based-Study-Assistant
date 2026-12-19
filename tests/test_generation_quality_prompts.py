import unittest

from features.summarizer import _summary_instruction
from features.detailed_notes import _detailed_notes_instruction


class TestGenerationGroundingInstructions(unittest.TestCase):
    def test_summary_requires_exact_source_identifiers(self):
        prompt = _summary_instruction()
        self.assertIn("SOURCE TRACEABILITY", prompt)
        self.assertIn("Never invent evidence numbers", prompt)
        self.assertIn("omitted part of the lecture", prompt)

    def test_detailed_notes_require_exact_source_identifiers(self):
        prompt = _detailed_notes_instruction()
        self.assertIn("SOURCE TRACEABILITY", prompt)
        self.assertIn("never invent or misapply evidence numbers", prompt)
        self.assertIn("do not fill the gap with textbook knowledge", prompt)


if __name__ == "__main__":
    unittest.main()
