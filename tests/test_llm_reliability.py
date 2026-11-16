import unittest
from unittest import mock

try:
    from core.llm import invoke_with_retry
    HAS_LLM_RUNTIME = True
except ModuleNotFoundError:
    HAS_LLM_RUNTIME = False


class FakeResponse:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}


class FakeProviderError(Exception):
    def __init__(self, status_code):
        super().__init__("provider failed")
        self.response = FakeResponse(status_code)


@unittest.skipUnless(HAS_LLM_RUNTIME, "langchain-groq is not installed")
class TestLLMRetries(unittest.TestCase):
    def test_retries_transient_status_then_returns_response(self):
        llm = mock.Mock()
        llm.invoke.side_effect = [FakeProviderError(503), "success"]
        with mock.patch("core.llm.time.sleep"):
            result = invoke_with_retry(llm, "prompt", max_attempts=2)
        self.assertEqual(result, "success")
        self.assertEqual(llm.invoke.call_count, 2)

    def test_does_not_retry_unrelated_status(self):
        llm = mock.Mock()
        llm.invoke.side_effect = FakeProviderError(401)
        with mock.patch("core.llm.time.sleep") as sleep:
            with self.assertRaises(FakeProviderError):
                invoke_with_retry(llm, "prompt", max_attempts=3)
        self.assertEqual(llm.invoke.call_count, 1)
        sleep.assert_not_called()
