import unittest

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, AIMessage

from core.rag_engine import (
    DEFAULT_FALLBACK,
    _retrieval_has_weak_support,
    build_retrieval_query,
    build_prompt,
)


class TestRagRetrievalQuality(unittest.TestCase):
    def test_follow_up_query_includes_prior_turn_for_retrieval(self):
        history = [
            HumanMessage(content="Explain self-attention in Transformers"),
            AIMessage(content="Self-attention uses Query, Key and Value vectors to weigh token relationships."),
        ]
        rewritten = build_retrieval_query("Explain the second step again", history)
        self.assertIn("Query", rewritten)
        self.assertIn("self-attention", rewritten.lower())
        self.assertIn("second step", rewritten.lower())

    def test_hinglish_follow_up_is_expanded(self):
        history = [
            HumanMessage(content="Self-attention kya hota hai?"),
            AIMessage(content="It uses Query, Key and Value vectors to calculate attention weights."),
        ]
        rewritten = build_retrieval_query("Isko simple words mein samjhao", history)
        self.assertIn("self-attention", rewritten.lower())
        self.assertIn("simple words mein", rewritten.lower())

    def test_hindi_follow_up_is_expanded(self):
        history = [
            HumanMessage(content="Self-attention क्या होता है?"),
            AIMessage(content="इसमें Query, Key और Value vectors का उपयोग होता है।"),
        ]
        rewritten = build_retrieval_query("इसे सरल भाषा में समझाओ", history)
        self.assertIn("Self-attention", rewritten)
        self.assertIn("समझाओ", rewritten)

    def test_standalone_question_is_not_expanded(self):
        history = [
            HumanMessage(content="Explain self-attention"),
            AIMessage(content="It uses Q, K and V."),
        ]
        for query in (
            "Define gradient descent and list its practical applications.",
            "What is BM25?",
        ):
            self.assertEqual(build_retrieval_query(query, history), query)

    def test_follow_up_relevance_query_uses_previous_question_not_answer_as_evidence(self):
        from core.rag_engine import build_relevance_check_query
        history = [
            HumanMessage(content="Explain self-attention in Transformers"),
            AIMessage(content="The lecture says Query, Key and Value are used in attention."),
        ]
        relevance_query = build_relevance_check_query("Explain the second step again", history)
        self.assertIn("self-attention", relevance_query.lower())
        self.assertIn("second step", relevance_query.lower())
        self.assertNotIn("Query, Key and Value", relevance_query)

    def test_unrelated_weak_retrieval_is_rejected(self):
        docs = [
            ( -2.4, Document(page_content="The brain prefers comfort and avoids difficult tasks.")),
            ( -3.0, Document(page_content="Daily rituals build tolerance to discomfort.")),
        ]
        self.assertTrue(_retrieval_has_weak_support("blockchain consensus mechanisms", docs))

    def test_relevant_retrieval_is_not_rejected(self):
        docs = [
            (-1.2, Document(page_content="Hesitation prevents transformation by delaying action.")),
        ]
        self.assertFalse(_retrieval_has_weak_support("Why is hesitation the enemy of transformation?", docs))

    def test_hindi_query_is_not_rejected_only_for_cross_script_mismatch(self):
        docs = [
            (-2.4, Document(page_content="Self-attention weighs relationships between tokens.")),
        ]
        self.assertFalse(_retrieval_has_weak_support("सेल्फ अटेंशन क्या है?", docs))

    def test_translated_hindi_query_does_not_reject_english_only_evidence(self):
        docs = [
            (-2.4, Document(page_content="Self-attention weighs relationships between tokens.")),
        ]
        self.assertFalse(
            _retrieval_has_weak_support(
                "What is self-attention?",
                docs,
                original_query="सेल्फ अटेंशन क्या है?",
            )
        )

    def test_translated_hinglish_query_does_not_reject_hindi_script_evidence(self):
        docs = [
            (-2.4, Document(page_content="सेल्फ अटेंशन में tokens के बीच संबंधों को महत्व दिया जाता है।")),
        ]
        self.assertFalse(
            _retrieval_has_weak_support(
                "What is self-attention?",
                docs,
                original_query="Self-attention kya hota hai?",
            )
        )

    def test_prompt_requires_direct_evidence_and_fallback(self):
        prompt = build_prompt("Explain this", [], "")
        self.assertIn(DEFAULT_FALLBACK, prompt)
        self.assertIn("directly support", prompt)
        self.assertIn("conversation history is not evidence", prompt.lower())


if __name__ == "__main__":
    unittest.main()
