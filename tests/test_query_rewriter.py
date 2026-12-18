import unittest
from types import SimpleNamespace

from core.query_rewriter import rewrite_follow_up_query


class TestFollowUpQueryRewriter(unittest.TestCase):
    def test_standalone_question_is_unchanged(self):
        query = "What is the self-attention mechanism?"
        history = [
            SimpleNamespace(type="human", content="Explain tokenization."),
            SimpleNamespace(type="ai", content="Tokenization splits text into tokens."),
        ]
        self.assertEqual(rewrite_follow_up_query(query, history), query)

    def test_english_follow_up_uses_previous_question_and_answer(self):
        history = [
            SimpleNamespace(type="human", content="Explain the transformer encoder."),
            SimpleNamespace(
                type="ai",
                content="The encoder uses multi-head self-attention and a feed-forward network.",
            ),
        ]
        rewritten = rewrite_follow_up_query("Explain the second one again", history)
        self.assertIn("Current follow-up question", rewritten)
        self.assertIn("Previous student question: Explain the transformer encoder.", rewritten)
        self.assertIn("multi-head self-attention", rewritten)

    def test_hinglish_follow_up_uses_context(self):
        history = [
            SimpleNamespace(type="human", content="What is overfitting?"),
            SimpleNamespace(type="ai", content="Overfitting occurs when a model memorizes training data."),
        ]
        rewritten = rewrite_follow_up_query("Isko avoid kaise karte hain?", history)
        self.assertIn("Previous student question: What is overfitting?", rewritten)
        self.assertIn("memorizes training data", rewritten)

    def test_hindi_follow_up_uses_context(self):
        history = [
            SimpleNamespace(type="human", content="क्लस्टरिंग क्या है?"),
            SimpleNamespace(type="ai", content="क्लस्टरिंग समान डेटा पॉइंट्स को समूहों में रखती है।"),
        ]
        rewritten = rewrite_follow_up_query("इसे दोबारा समझाओ", history)
        self.assertIn("Previous student question", rewritten)
        self.assertIn("क्लस्टरिंग क्या है?", rewritten)

    def test_no_history_does_not_change_question(self):
        query = "Explain the second one again"
        self.assertEqual(rewrite_follow_up_query(query, []), query)

    def test_context_is_bounded(self):
        history = [
            SimpleNamespace(type="human", content="What is this?"),
            SimpleNamespace(type="ai", content="Long explanation " * 500),
        ]
        rewritten = rewrite_follow_up_query("Explain it again", history, max_context_chars=500)
        self.assertLessEqual(len(rewritten), 650)


if __name__ == "__main__":
    unittest.main()
