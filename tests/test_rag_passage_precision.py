import os
import unittest
from unittest.mock import patch

from langchain_core.documents import Document

from core.rag_engine import _prune_distant_weak_passages


class TestRagPassagePrecision(unittest.TestCase):
    def _doc(self, text, chunk_id):
        return Document(
            page_content=text,
            metadata={
                "filename": "How_to_Force_Your_Brain_to_Crave_Doing_Hard_Things.txt",
                "document_chunk": chunk_id,
            },
        )

    def test_hesitation_question_keeps_direct_evidence_and_drops_distant_noise(self):
        ranked = [
            (2.2, self._doc("Action kills overthinking and hesitation is the enemy of transformation.", 20)),
            (1.4, self._doc("3-second kill switch. Every time you hesitate, your brain wins. You have 3 seconds to act.", 16)),
            (0.5, self._doc("People dream and never move. The longer you obey this voice, the more you become a slave to your own mind.", 8)),
            (0.2, self._doc("Daily rituals train your brain to submit. Your goal is to act until your brain follows.", 23)),
            (0.1, self._doc("The easy way builds watchers and consumers who dream and never move.", 7)),
        ]
        kept = _prune_distant_weak_passages(
            "According to this lecture, why is hesitation described as the enemy of transformation?",
            ranked,
        )
        self.assertEqual([doc.metadata["document_chunk"] for _, doc in kept], [20, 16])

    def test_kill_switch_question_keeps_nearby_countdown_chunk(self):
        ranked = [
            (2.3, self._doc("Step three, the 3-second kill switch.", 15)),
            (1.8, self._doc("3-second kill switch. Every time you hesitate, your brain wins. You have 3 seconds to act.", 16)),
            (1.0, self._doc("3 2 1 move. You see the workout and doubt yourself. 3 2 1 begin. No thoughts, just movement.", 18)),
            (0.4, self._doc("Daily rituals train your brain to submit. Your goal is to act until your brain follows.", 23)),
            (0.2, self._doc("Your brain does not care about your goals; it only cares about survival.", 3)),
        ]
        kept = _prune_distant_weak_passages(
            "Explain the 3-second kill switch procedure in simple steps.",
            ranked,
        )
        self.assertEqual([doc.metadata["document_chunk"] for _, doc in kept], [15, 16, 18])

    def test_kill_switch_pruning_survives_legacy_high_overlap_setting(self):
        ranked = [
            (2.3, self._doc("Step three, the 3-second kill switch.", 15)),
            (1.8, self._doc("Every time you hesitate, kill switch. Every time you hesitate, your brain wins. That is why you have 3 seconds to act.", 16)),
            (1.0, self._doc("3 2 1 move. You see the workout and doubt yourself. 3 2 1 begin.", 18)),
            (0.4, self._doc("Daily rituals train your brain to submit. Your goal is to act until your brain follows.", 23)),
            (0.2, self._doc("Your brain does not care about your goals; it only cares about survival.", 3)),
        ]
        with patch.dict(os.environ, {"RAG_PASSAGE_MIN_OVERLAP": "0.90"}):
            kept = _prune_distant_weak_passages(
                "Explain the 3-second kill switch procedure in simple steps.",
                ranked,
            )
        self.assertEqual([doc.metadata["document_chunk"] for _, doc in kept], [15, 16, 18])

    def test_hinglish_question_can_prune_noise_in_english_transcript(self):
        ranked = [
            (2.2, self._doc("Action kills overthinking and hesitation is the enemy of transformation.", 20)),
            (1.4, self._doc("Every time you hesitate, your brain wins. You have 3 seconds to act.", 16)),
            (0.5, self._doc("People dream and never move. The longer you obey this voice, the more you become a slave to your own mind.", 8)),
            (0.2, self._doc("Daily rituals train your brain to submit. Your goal is to act until your brain follows.", 23)),
        ]
        kept = _prune_distant_weak_passages(
            "Hesitation kaise action ko rokta hai aur transformation ko affect karta hai?",
            ranked,
        )
        self.assertEqual([doc.metadata["document_chunk"] for _, doc in kept], [20, 16])

    def test_cross_script_query_is_not_pruned(self):
        ranked = [
            (1.0, self._doc("Self-attention weighs relationships between tokens.", 1)),
            (0.8, self._doc("The model uses Query, Key and Value vectors.", 2)),
            (0.2, self._doc("This passage discusses another related concept.", 30)),
        ]
        kept = _prune_distant_weak_passages("सेल्फ अटेंशन क्या है?", ranked)
        self.assertEqual(len(kept), 3)

    def test_one_anchor_does_not_trigger_pruning(self):
        ranked = [
            (1.0, self._doc("Hesitation is the enemy of transformation.", 20)),
            (0.5, self._doc("The brain likes comfort and avoids pressure.", 2)),
            (0.2, self._doc("Daily rituals can build discipline.", 30)),
        ]
        kept = _prune_distant_weak_passages("Why is hesitation the enemy of transformation?", ranked)
        self.assertEqual(len(kept), 3)

    def test_unindexed_or_different_sources_are_preserved(self):
        docs = [
            (1.0, Document(page_content="Hesitation is the enemy of transformation.", metadata={"filename": "a.txt"})),
            (0.8, Document(page_content="Action kills overthinking.", metadata={"filename": "b.txt"})),
            (0.2, Document(page_content="A related passage without chunk identity.", metadata={"filename": "c.txt"})),
        ]
        kept = _prune_distant_weak_passages("Why is hesitation the enemy of transformation?", docs)
        self.assertEqual(len(kept), 3)


if __name__ == "__main__":
    unittest.main()
