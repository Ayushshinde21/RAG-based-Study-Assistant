import os
import sys
import types as py_types
import unittest
from unittest import mock

from core import llm


class TestProviderAwareBudgets(unittest.TestCase):
    def test_auto_route_keeps_quiz_and_chat_on_groq(self):
        with mock.patch.dict(os.environ, {
            "AI_PROVIDER": "auto",
            "GEMINI_API_KEY": "test-key",
        }, clear=False), mock.patch("core.llm.is_gemini_ready", return_value=True):
            self.assertEqual(llm.get_task_provider("summary"), "gemini")
            self.assertEqual(llm.get_task_provider("detailed_notes"), "gemini")
            self.assertEqual(llm.get_task_provider("lecture_map"), "gemini")
            self.assertEqual(llm.get_task_provider("quiz"), "groq")
            self.assertEqual(llm.get_task_provider("chat"), "groq")

    def test_missing_or_empty_usage_metadata_is_not_counted_as_zero_tokens(self):
        response = py_types.SimpleNamespace(usage_metadata=py_types.SimpleNamespace(
            prompt_token_count=0, candidates_token_count=0, total_token_count=0
        ))
        self.assertIsNone(llm._usage_tokens(response))

    def test_task_budget_uses_selected_provider_scheduler(self):
        with mock.patch("core.llm.get_task_provider", side_effect=lambda task: "gemini" if task in {"summary", "detailed_notes", "lecture_map"} else "groq"), \
             mock.patch.object(llm._GEMINI_TOKEN_SCHEDULER, "tpm_budget", 90000), \
             mock.patch.object(llm._TOKEN_SCHEDULER, "tpm_budget", 6000):
            self.assertEqual(llm.get_task_token_budget("summary"), 90000)
            self.assertEqual(llm.get_task_token_budget("quiz"), 6000)
            self.assertTrue(llm.prompt_fits_token_budget("x" * 15000, 1000, task="summary"))
            self.assertFalse(llm.prompt_fits_token_budget("x" * 15000, 1000, task="quiz"))


if __name__ == "__main__":
    unittest.main()

class TestGeminiChatModelAdapter(unittest.TestCase):
    def _fake_google_sdk(self):
        google_module = py_types.ModuleType("google")
        google_genai_module = py_types.ModuleType("google.genai")
        google_types_module = py_types.ModuleType("google.genai.types")

        class FakeHttpOptions:
            def __init__(self, timeout=None):
                self.timeout = timeout

        class FakeThinkingConfig:
            def __init__(self, thinking_level="LOW"):
                self.thinking_level = thinking_level

        class FakeGenerateContentConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        google_types_module.HttpOptions = FakeHttpOptions
        google_types_module.ThinkingConfig = FakeThinkingConfig
        google_types_module.GenerateContentConfig = FakeGenerateContentConfig

        class FakeModels:
            def generate_content(self, *, model, contents, config):
                return py_types.SimpleNamespace(
                    text=f"complete:{model}:{contents}",
                    usage_metadata=py_types.SimpleNamespace(
                        prompt_token_count=10,
                        candidates_token_count=5,
                        total_token_count=15,
                    ),
                )

            def generate_content_stream(self, *, model, contents, config):
                yield py_types.SimpleNamespace(text="first ", usage_metadata=None)
                yield py_types.SimpleNamespace(text="second", usage_metadata=py_types.SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=5,
                    total_token_count=15,
                ))

        class FakeClient:
            def __init__(self, *, api_key, http_options):
                self.api_key = api_key
                self.http_options = http_options
                self.models = FakeModels()

        google_genai_module.Client = FakeClient
        google_genai_module.types = google_types_module
        google_module.genai = google_genai_module
        return {
            "google": google_module,
            "google.genai": google_genai_module,
            "google.genai.types": google_types_module,
        }

    def test_gemini_adapter_invoke_maps_text_and_usage(self):
        fake_modules = self._fake_google_sdk()
        with mock.patch.dict(sys.modules, fake_modules), mock.patch.dict(os.environ, {"GEMINI_THINKING_LEVEL": "low"}):
            llm_model = llm.GeminiChatModel(model="gemini-3.8-flash", api_key="test-key")
            result = llm_model.invoke("hello")
        self.assertEqual(result.content, "complete:gemini-3.8-flash:hello")
        self.assertEqual(result.usage_metadata["total_tokens"], 15)

    def test_gemini_adapter_streams_text_and_preserves_output_binding(self):
        fake_modules = self._fake_google_sdk()
        with mock.patch.dict(sys.modules, fake_modules):
            llm_model = llm.GeminiChatModel(model="gemini-3.8-flash", api_key="test-key")
            bound = llm_model.bind(max_tokens=321)
            chunks = list(bound.stream("notes"))
        self.assertEqual("".join(chunk.content for chunk in chunks), "first second")
        self.assertEqual(bound.max_output_tokens, 321)
        self.assertEqual(llm_model.max_output_tokens, 4096)
