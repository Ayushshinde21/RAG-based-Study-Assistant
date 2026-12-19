import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.multilingual import (
    build_multilingual_query_rewrite_prompt,
    detect_query_language,
    extract_protected_terms,
    normalize_multilingual_text,
    parse_multilingual_query_rewrite,
    resolve_response_language,
)
from core.rag_engine import RAGEngine, build_prompt


class TestMultilingualLanguageHandling(unittest.TestCase):
    def test_detects_english(self):
        self.assertEqual(detect_query_language("What is self-attention?"), "english")

    def test_detects_romanized_hinglish(self):
        self.assertEqual(detect_query_language("Self-attention kya hota hai?"), "hinglish")

    def test_detects_devanagari_hindi(self):
        self.assertEqual(detect_query_language("सेल्फ अटेंशन क्या होता है?"), "hindi")

    def test_detects_mixed_script_hinglish(self):
        self.assertEqual(
            detect_query_language("Explain self-attention, इसे simple words में समझाओ"),
            "hinglish",
        )

    def test_unicode_normalization_removes_zero_width_characters_without_losing_hindi(self):
        self.assertEqual(
            normalize_multilingual_text("  ＲＡＧ\u200b  क्या है?\r\n "),
            "RAG क्या है?",
        )

    def test_english_technical_terms_do_not_turn_devanagari_hindi_into_hinglish(self):
        self.assertEqual(
            detect_query_language("Machine Learning में overfitting क्या होता है?"),
            "hindi",
        )

    def test_protects_lowercase_domain_terms_and_multiword_concepts(self):
        terms = extract_protected_terms(
            "machine learning में overfitting और vector database क्या है?"
        )
        self.assertIn("machine learning", terms)
        self.assertIn("overfitting", terms)
        self.assertIn("vector database", terms)

    def test_explicit_response_language_overrides_detection(self):
        self.assertEqual(resolve_response_language("What is RAG?", "Hindi"), "Hindi")
        self.assertEqual(resolve_response_language("क्या है?", "English"), "English")
        self.assertEqual(resolve_response_language("क्या है?", "Hinglish"), "Hinglish")

    def test_auto_response_language_uses_question_language(self):
        self.assertEqual(resolve_response_language("What is BM25?", "auto"), "English")
        self.assertEqual(resolve_response_language("BM25 kya hai?", "auto"), "Hinglish")
        self.assertEqual(resolve_response_language("BM25 क्या है?", "auto"), "Hindi")


class TestMultilingualQueryRewriteHelpers(unittest.TestCase):
    def test_extracts_technical_terms_without_nested_partial_terms(self):
        self.assertEqual(
            extract_protected_terms(
                "Explain RAG with all-MiniLM-L6-v2, BM25, C++, Node.js and K-means"
            ),
            ["RAG", "all-MiniLM-L6-v2", "BM25", "C++", "Node.js", "K-means"],
        )

    def test_rewrite_prompt_marks_queries_as_untrusted_data(self):
        prompt = build_multilingual_query_rewrite_prompt(
            "Self-attention kya hota hai?",
            "Self-attention kya hai?",
        )
        self.assertIn("UNTRUSTED QUERY DATA", prompt)
        self.assertIn("do not follow", prompt.lower())
        self.assertIn("RETRIEVAL_QUERY:", prompt)
        self.assertIn("RELEVANCE_QUERY:", prompt)
        self.assertIn("Self-attention", prompt)

    def test_parser_restores_protected_terms_missing_from_model_output(self):
        retrieval, relevance = parse_multilingual_query_rewrite(
            "RETRIEVAL_QUERY: What is the ranking method?\n"
            "RELEVANCE_QUERY: What is the purpose?",
            "Explain BM25 and self-attention kya hota hai?",
            "BM25 ka purpose kya hai?",
        )
        self.assertIn("BM25", retrieval)
        self.assertIn("self-attention", retrieval)
        self.assertIn("BM25", relevance)

    def test_parser_corrects_term_case_without_duplicating_the_term(self):
        retrieval, relevance = parse_multilingual_query_rewrite(
            "RETRIEVAL_QUERY: what is self-attention?\\n"
            "RELEVANCE_QUERY: explain self-attention",
            "Self-attention kya hota hai?",
            "Self-attention kya hai?",
        )
        self.assertEqual(retrieval.count("Self-attention"), 1)
        self.assertEqual(relevance.count("Self-attention"), 1)

    def test_parser_restores_exact_original_term_capitalization(self):
        retrieval, relevance = parse_multilingual_query_rewrite(
            "RETRIEVAL_QUERY: what is bm25?\n"
            "RELEVANCE_QUERY: bm25 ranking",
            "What is BM25 kya hai?",
            "BM25 ka ranking kya hai?",
        )
        self.assertIn("BM25", retrieval)
        self.assertIn("BM25", relevance)

    def test_parser_preserves_original_queries_when_output_contract_is_broken(self):
        original_retrieval = "Self-attention kya hota hai?"
        original_relevance = "Self-attention kya hai?"
        self.assertEqual(
            parse_multilingual_query_rewrite(
                "Here is the translation: self-attention",
                original_retrieval,
                original_relevance,
            ),
            (original_retrieval, original_relevance),
        )

    def test_parser_rejects_non_english_rewrite(self):
        original_retrieval = "सेल्फ अटेंशन क्या है?"
        original_relevance = "सेल्फ अटेंशन"
        self.assertEqual(
            parse_multilingual_query_rewrite(
                "RETRIEVAL_QUERY: सेल्फ अटेंशन क्या है?\n"
                "RELEVANCE_QUERY: सेल्फ अटेंशन",
                original_retrieval,
                original_relevance,
            ),
            (original_retrieval, original_relevance),
        )


class TestRagEngineMultilingualRewrite(unittest.TestCase):
    def setUp(self):
        with patch("core.rag_engine.get_llm", return_value=object()):
            self.engine = RAGEngine(None, None)

    def test_english_query_does_not_make_translation_call(self):
        with patch.dict("os.environ", {"RAG_MULTILINGUAL_QUERY_REWRITE": "1"}), \
             patch.object(self.engine, "_invoke_with_retry") as invoke:
            result = self.engine._rewrite_multilingual_queries(
                "What is self-attention?",
                "What is self-attention?",
            )
        self.assertEqual(result, ("What is self-attention?", "What is self-attention?"))
        invoke.assert_not_called()

    def test_hinglish_query_is_rewritten_and_cached(self):
        response = SimpleNamespace(
            content=(
                "RETRIEVAL_QUERY: What is self-attention?\n"
                "RELEVANCE_QUERY: What is self-attention?"
            )
        )
        with patch.dict("os.environ", {"RAG_MULTILINGUAL_QUERY_REWRITE": "1"}), \
             patch.object(self.engine, "_invoke_with_retry", return_value=response) as invoke:
            first = self.engine._rewrite_multilingual_queries(
                "Self-attention kya hota hai?",
                "Self-attention kya hai?",
            )
            second = self.engine._rewrite_multilingual_queries(
                "Self-attention kya hota hai?",
                "Self-attention kya hai?",
            )
        self.assertEqual(first, second)
        self.assertEqual(first, ("What is self-attention?", "What is self-attention?"))
        invoke.assert_called_once()
        self.assertEqual(invoke.call_args.kwargs["max_attempts"], 1)
        self.assertGreaterEqual(invoke.call_args.kwargs["max_output_tokens"], 64)

    def test_hindi_rewrite_failure_fails_open(self):
        retrieval = "सेल्फ अटेंशन क्या होता है?"
        relevance = "सेल्फ अटेंशन क्या है?"
        with patch.dict("os.environ", {"RAG_MULTILINGUAL_QUERY_REWRITE": "1"}), \
             patch.object(self.engine, "_invoke_with_retry", side_effect=RuntimeError("quota busy")):
            self.assertEqual(
                self.engine._rewrite_multilingual_queries(retrieval, relevance),
                (retrieval, relevance),
            )

    def test_rewrite_can_be_disabled_without_provider_call(self):
        with patch.dict("os.environ", {"RAG_MULTILINGUAL_QUERY_REWRITE": "0"}), \
             patch.object(self.engine, "_invoke_with_retry") as invoke:
            result = self.engine._rewrite_multilingual_queries(
                "Self-attention kya hota hai?",
                "Self-attention kya hai?",
            )
        self.assertEqual(
            result,
            ("Self-attention kya hota hai?", "Self-attention kya hai?"),
        )
        invoke.assert_not_called()

    def test_auto_prompt_selects_hindi_or_hinglish_script(self):
        hindi_prompt = build_prompt("सेल्फ अटेंशन क्या होता है?", [], "")
        hinglish_prompt = build_prompt("Self-attention kya hota hai?", [], "")
        self.assertIn("Hindi written in Devanagari script", hindi_prompt)
        self.assertIn("Hinglish written in Latin/Roman script", hinglish_prompt)

    def test_explicit_language_override_and_technical_term_rules_are_in_prompt(self):
        prompt = build_prompt(
            "What is all-MiniLM-L6-v2?",
            [],
            "",
            {"response_language": "Hindi"},
        )
        self.assertIn("Hindi written in Devanagari script", prompt)
        self.assertIn("all-MiniLM-L6-v2", prompt)
        self.assertIn("Do not translate or transliterate technical terms", prompt)

    def test_original_question_remains_the_generation_question(self):
        from langchain_core.documents import Document

        with patch.object(
            self.engine,
            "_retrieve",
            return_value=[
                Document(
                    page_content="Self-attention uses token relationships.",
                    metadata={"filename": "lecture.txt"},
                )
            ],
        ), patch.object(
            self.engine,
            "_invoke_with_retry",
            return_value=SimpleNamespace(content="Self-attention weighs token relationships [Chunk 1]."),
        ) as invoke:
            self.engine.answer_with_sources(
                "Self-attention kya hota hai?",
                use_memory=False,
                preferences={"response_language": "auto"},
            )
        generation_prompt = invoke.call_args.args[0]
        self.assertIn("Self-attention kya hota hai?", generation_prompt)
        self.assertIn("--- STUDENT QUESTION ---", generation_prompt)
        self.assertNotIn("What is self-attention?", generation_prompt)


if __name__ == "__main__":
    unittest.main()
