import os
import sys
import types
import unittest
from unittest import mock

from core.llm import get_groq_task_config, get_groq_llm


class TestFeatureModelRouting(unittest.TestCase):
    def test_default_models_and_reasoning_effort(self):
        with mock.patch.dict(os.environ, {"GROQ_MODEL": "openai/gpt-oss-120b", "GROQ_REASONING_EFFORT": "medium"}, clear=True):
            self.assertEqual(
                get_groq_task_config("summary"),
                {"task": "summary", "model": "openai/gpt-oss-20b", "reasoning_effort": "low"},
            )
            self.assertEqual(
                get_groq_task_config("quiz"),
                {"task": "quiz", "model": "openai/gpt-oss-20b", "reasoning_effort": "low"},
            )
            self.assertEqual(
                get_groq_task_config("detailed_notes"),
                {"task": "detailed_notes", "model": "openai/gpt-oss-20b", "reasoning_effort": "low"},
            )
            self.assertEqual(
                get_groq_task_config("chat"),
                {"task": "chat", "model": "openai/gpt-oss-20b", "reasoning_effort": "low"},
            )

    def test_feature_specific_overrides_take_priority(self):
        env = {
            "GROQ_MODEL": "openai/gpt-oss-120b",
            "GROQ_SUMMARY_MODEL": "openai/gpt-oss-120b",
            "GROQ_SUMMARY_REASONING_EFFORT": "high",
            "GROQ_QUIZ_MODEL": "custom/quiz-model",
            "GROQ_QUIZ_REASONING_EFFORT": "medium",
            "GROQ_CHAT_MODEL": "openai/gpt-oss-120b",
            "GROQ_DETAILED_NOTES_MODEL": "openai/gpt-oss-120b",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                get_groq_task_config("summary"),
                {"task": "summary", "model": "openai/gpt-oss-120b", "reasoning_effort": "high"},
            )
            self.assertEqual(
                get_groq_task_config("quiz")["model"], "custom/quiz-model"
            )
            self.assertEqual(
                get_groq_task_config("quiz")["reasoning_effort"], "medium"
            )
            self.assertEqual(
                get_groq_task_config("chat")["model"], "openai/gpt-oss-120b"
            )
            self.assertEqual(
                get_groq_task_config("detailed_notes")["model"], "openai/gpt-oss-120b"
            )

    def test_groq_client_receives_routed_model_and_low_reasoning(self):
        captured = {}

        class FakeChatGroq:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        fake_module = types.ModuleType("langchain_groq")
        fake_module.ChatGroq = FakeChatGroq
        env = {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "openai/gpt-oss-120b"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.dict(sys.modules, {"langchain_groq": fake_module}):
                get_groq_llm(task="summary")
        self.assertEqual(captured["model"], "openai/gpt-oss-20b")
        self.assertEqual(captured["reasoning_effort"], "low")
        self.assertEqual(captured["model_kwargs"], {"include_reasoning": False})

    def test_invalid_feature_reasoning_effort_is_rejected(self):
        with mock.patch.dict(os.environ, {"GROQ_SUMMARY_REASONING_EFFORT": "xhigh"}, clear=True):
            with self.assertRaisesRegex(ValueError, "must be low, medium, or high"):
                get_groq_task_config("summary")


if __name__ == "__main__":
    unittest.main()
