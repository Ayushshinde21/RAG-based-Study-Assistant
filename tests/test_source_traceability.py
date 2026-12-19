import unittest

from features.source_traceability import validate_evidence_references


class TestEvidenceReferenceValidation(unittest.TestCase):
    def test_preserves_ids_that_exist_in_source(self):
        source = "[Evidence 001 | lecture.txt] text\n[Evidence 012 | lecture.txt] more text"
        generated = "Claim A [Evidence 001]. Claim B [Evidence 012]."
        self.assertEqual(validate_evidence_references(generated, source), generated)

    def test_removes_unknown_ids(self):
        source = "[Evidence 001 | lecture.txt] text"
        generated = "Supported [Evidence 001]. Unsupported [Evidence 099]."
        cleaned = validate_evidence_references(generated, source)
        self.assertIn("[Evidence 001]", cleaned)
        self.assertNotIn("[Evidence 099]", cleaned)

    def test_removes_evidence_ids_when_sources_have_no_evidence_labels(self):
        generated = "A claim [Evidence 004] from this material."
        self.assertEqual(validate_evidence_references(generated, "No evidence labels."), "A claim  from this material.")

    def test_validates_full_source_label_references(self):
        source = "[Evidence 004 | lecture.txt | chunk 4] source passage"
        generated = "Valid [Evidence 004 | lecture.txt]. Invalid [Evidence 099 | wrong.txt]."
        cleaned = validate_evidence_references(generated, source)
        self.assertIn("[Evidence 004 | lecture.txt]", cleaned)
        self.assertNotIn("Evidence 099", cleaned)


if __name__ == "__main__":
    unittest.main()
