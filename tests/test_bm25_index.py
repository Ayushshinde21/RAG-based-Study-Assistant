import unittest

from core.bm25_index import tokenize_bm25


class TestMultilingualBM25Tokenizer(unittest.TestCase):
    def test_english_and_technical_terms_are_normalized(self):
        tokens = tokenize_bm25("Self-Attention, Node.js, C++, and vector databases")
        self.assertIn("self-attention", tokens)
        self.assertIn("node.js", tokens)
        self.assertIn("c++", tokens)
        self.assertIn("vector", tokens)
        self.assertIn("self-attention__node.js", tokens)

    def test_devanagari_and_hinglish_terms_are_preserved(self):
        tokens = tokenize_bm25("Transformer mein self-attention kaise kaam karta hai?")
        self.assertIn("transformer", tokens)
        self.assertIn("mein", tokens)
        self.assertIn("self-attention", tokens)
        self.assertIn("kaise", tokens)

    def test_single_letter_attention_identifiers_are_preserved(self):
        tokens = tokenize_bm25("Query Q Key K Value V")
        self.assertIn("q", tokens)
        self.assertIn("k", tokens)
        self.assertIn("v", tokens)

    def test_negation_is_not_removed(self):
        tokens = tokenize_bm25("Do not ignore the warning")
        self.assertIn("not", tokens)
        self.assertIn("ignore", tokens)

    def test_unicode_normalization_is_stable(self):
        self.assertEqual(tokenize_bm25("ＡＢＣ"), tokenize_bm25("ABC"))


if __name__ == "__main__":
    unittest.main()
