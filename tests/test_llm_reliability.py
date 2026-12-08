import os
import threading
import unittest
from unittest import mock

try:
    from core.llm import (
        GenerationQueueBusy,
        RequestBudgetError,
        TokenBudgetError,
        _TokenRequestScheduler,
        _duration_seconds,
        _usage_tokens,
        invoke_with_retry,
    )
    HAS_LLM_RUNTIME = True
except ModuleNotFoundError:
    HAS_LLM_RUNTIME = False


class FakeResponse:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}


class FakeProviderError(Exception):
    def __init__(self, status_code, headers=None, message="provider failed"):
        super().__init__(message)
        self.response = FakeResponse(status_code, headers)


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
        with self.assertRaises(FakeProviderError):
            invoke_with_retry(llm, "prompt", max_attempts=3)
        self.assertEqual(llm.invoke.call_count, 1)

    def test_estimator_reserves_input_and_output_tokens(self):
        scheduler = _TokenRequestScheduler()
        estimated_ascii = scheduler.estimate_input_tokens("x" * 250)
        self.assertGreaterEqual(estimated_ascii, 100)
        self.assertLess(estimated_ascii, 150)
        self.assertGreater(
            scheduler.estimate_input_tokens("नमस्ते" * 10),
            scheduler.estimate_input_tokens("hello!" * 10),
        )
        # UTF-8 storage bytes must not be multiplied into a fake token count.
        hindi = scheduler.estimate_input_tokens("नमस्ते" * 100)
        self.assertLess(hindi, 1_000)
        with self.assertRaises(TokenBudgetError):
            scheduler.acquire("x" * 20_000, 1_000)

    def test_parses_groq_reset_duration_header(self):
        self.assertAlmostEqual(_duration_seconds("7.66s"), 7.66)
        self.assertAlmostEqual(_duration_seconds("1m2.5s"), 62.5)

    def test_reads_usage_metadata_for_budget_reconciliation(self):
        response = type("Response", (), {"usage_metadata": {"input_tokens": 120, "output_tokens": 80}})()
        self.assertEqual(_usage_tokens(response), 200)

    def test_actual_usage_releases_unused_token_reservation(self):
        with mock.patch.dict(os.environ, {"GROQ_TPM_BUDGET": "1200", "GROQ_TPD_BUDGET": "10000"}):
            scheduler = _TokenRequestScheduler()
            first = scheduler.acquire("a" * 500, 500)
            scheduler.finish(first, actual_tokens=300)
            second = scheduler.acquire("b" * 500, 500)
            self.assertIsNotNone(second)
            scheduler.finish(second, actual_tokens=300)

    def test_429_uses_groq_token_reset_header_for_cooldown(self):
        with mock.patch.dict(os.environ, {"GROQ_TPM_BUDGET": "6000", "GROQ_TPD_BUDGET": "10000"}):
            scheduler = _TokenRequestScheduler()
            reservation = scheduler.acquire("short prompt", 100)
            before = __import__("time").monotonic()
            scheduler.finish(
                reservation,
                error=FakeProviderError(429, {"x-ratelimit-reset-tokens": "7.66s"}),
            )
            self.assertGreaterEqual(scheduler._cooldown_until - before, 7.0)


    def test_local_queue_wait_is_capped_even_if_old_env_has_30_minutes(self):
        with mock.patch.dict(os.environ, {"GROQ_QUEUE_WAIT_SECONDS": "1800"}):
            scheduler = _TokenRequestScheduler()
            self.assertEqual(scheduler.queue_wait_seconds, 180)

    def test_scheduler_enforces_rolling_requests_per_minute(self):
        with mock.patch.dict(os.environ, {
            "GROQ_TPM_BUDGET": "6000",
            "GROQ_TPD_BUDGET": "10000",
            "GROQ_RPM_BUDGET": "1",
            "GROQ_RPD_BUDGET": "10",
        }):
            scheduler = _TokenRequestScheduler()
            first = scheduler.acquire("first", 100)
            scheduler.finish(first, actual_tokens=50)
            first["timestamp"] -= 61
            second = scheduler.acquire("second", 100)
            scheduler.finish(second, actual_tokens=50)

    def test_scheduler_enforces_daily_request_budget(self):
        with mock.patch.dict(os.environ, {
            "GROQ_TPM_BUDGET": "6000",
            "GROQ_TPD_BUDGET": "10000",
            "GROQ_RPM_BUDGET": "10",
            "GROQ_RPD_BUDGET": "1",
        }):
            scheduler = _TokenRequestScheduler()
            first = scheduler.acquire("first", 100)
            scheduler.finish(first, actual_tokens=50)
            with self.assertRaises(RequestBudgetError):
                scheduler.acquire("second", 100)

    def test_scheduler_allows_two_inflight_requests_but_blocks_a_third(self):
        with mock.patch.dict(os.environ, {
            "GROQ_TPM_BUDGET": "6000",
            "GROQ_TPD_BUDGET": "10000",
            "GROQ_MAX_INFLIGHT_REQUESTS": "2",
        }):
            scheduler = _TokenRequestScheduler()
            first = scheduler.acquire("first", 100)
            second = scheduler.acquire("second", 100)
            third_acquired = threading.Event()
            third_reservation = []

            def acquire_third():
                reservation = scheduler.acquire("third", 100)
                third_reservation.append(reservation)
                third_acquired.set()

            worker = threading.Thread(target=acquire_third)
            worker.start()
            self.assertFalse(third_acquired.wait(timeout=0.05))
            scheduler.finish(first, actual_tokens=50)
            self.assertTrue(third_acquired.wait(timeout=1))
            scheduler.finish(second, actual_tokens=50)
            scheduler.finish(third_reservation[0], actual_tokens=50)
            worker.join(timeout=1)
            self.assertEqual(scheduler._in_flight, 0)


if __name__ == "__main__":
    unittest.main()
