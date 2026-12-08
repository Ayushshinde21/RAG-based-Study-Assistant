import math
import os
import re
import threading
import time
import unicodedata
from collections import deque
from contextlib import contextmanager
from typing import Any


DEFAULT_MODEL_NAME = "openai/gpt-oss-20b"
DEFAULT_MAX_OUTPUT_TOKENS = 900

# Fast task-specific defaults reduce time-to-first-token and long-form generation
# latency. Larger models remain available through per-task environment overrides.
TASK_MODEL_DEFAULTS = {
    "summary": ("GROQ_SUMMARY_MODEL", "openai/gpt-oss-20b"),
    "detailed_notes": ("GROQ_DETAILED_NOTES_MODEL", "openai/gpt-oss-20b"),
    "quiz": ("GROQ_QUIZ_MODEL", "openai/gpt-oss-20b"),
    "chat": ("GROQ_CHAT_MODEL", "openai/gpt-oss-20b"),
}
TASK_REASONING_DEFAULTS = {
    "summary": ("GROQ_SUMMARY_REASONING_EFFORT", "low"),
    "detailed_notes": ("GROQ_DETAILED_NOTES_REASONING_EFFORT", "low"),
    "quiz": ("GROQ_QUIZ_REASONING_EFFORT", "low"),
    "chat": ("GROQ_CHAT_REASONING_EFFORT", "low"),
}


class TokenBudgetError(RuntimeError):
    """Raised when one request cannot fit inside the configured token budget."""


class GenerationQueueBusy(RuntimeError):
    """Raised when a request cannot enter the shared generation queue in time."""


class RequestBudgetError(RuntimeError):
    """Raised when the application's rolling Groq request budget is exhausted."""


def _int_setting(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def get_groq_task_config(task: str = "default") -> dict[str, str]:
    """Resolve a model and reasoning effort for one application task.

    GROQ_MODEL remains the compatibility/default model. Groq fallback defaults route
    Summary, Detailed Notes, Quiz, and chat to GPT-OSS 20B unless overridden.
    Gemini is selected for Summary and Notes when AI_PROVIDER=auto and its key/SDK are ready.
    """
    task_key = str(task or "default").strip().lower()
    base_model = (os.getenv("GROQ_MODEL") or DEFAULT_MODEL_NAME).strip() or DEFAULT_MODEL_NAME
    base_effort = (os.getenv("GROQ_REASONING_EFFORT") or "low").strip().lower() or "low"

    if task_key in TASK_MODEL_DEFAULTS:
        model_env, task_default_model = TASK_MODEL_DEFAULTS[task_key]
        model_name = (os.getenv(model_env) or task_default_model or base_model).strip()
        effort_env, task_default_effort = TASK_REASONING_DEFAULTS[task_key]
        reasoning_effort = (
            os.getenv(effort_env) or task_default_effort or base_effort
        ).strip().lower()
    else:
        model_name = base_model
        reasoning_effort = base_effort

    if not model_name:
        model_name = base_model
    if reasoning_effort not in {"low", "medium", "high"}:
        raise ValueError(
            f"Reasoning effort for task '{task_key}' must be low, medium, or high."
        )
    return {"task": task_key, "model": model_name, "reasoning_effort": reasoning_effort}


def _configured_model_name(task: str = "default") -> str:
    return get_groq_task_config(task)["model"]


def _configured_api_key() -> str:
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if api_key:
        return api_key

    # load_dotenv() does not replace an already-defined but empty environment
    # variable. Read the local .env as a fallback for that specific case;
    # deployed environment variables/Secret Manager values still take priority.
    try:
        from pathlib import Path
        from dotenv import dotenv_values

        env_file = Path(__file__).resolve().parents[1] / ".env"
        return (dotenv_values(env_file).get("GROQ_API_KEY") or "").strip()
    except Exception:
        return ""


def get_groq_llm(*, response_mime_type: str | None = None, task: str = "default"):
    try:
        from langchain_groq import ChatGroq
    except ImportError as exc:
        raise RuntimeError("Install langchain-groq to use the Groq model integration.") from exc

    api_key = _configured_api_key()
    task_config = get_groq_task_config(task)
    model_name = task_config["model"]

    if not api_key:
        raise ValueError(
            "GROQ_API_KEY is missing. Set it in the server environment or local .env file."
        )

    timeout = max(30, int(os.getenv("LLM_TIMEOUT_SECONDS", "180")))
    config: dict[str, Any] = {
        "model": model_name,
        "api_key": api_key,
        "temperature": 0.2,
        "max_retries": 0,
        "timeout": timeout,
    }

    if model_name.startswith("openai/gpt-oss"):
        config["reasoning_effort"] = task_config["reasoning_effort"]
        config["model_kwargs"] = {"include_reasoning": False}
    else:
        config["reasoning_format"] = "hidden"

    if response_mime_type:
        if response_mime_type != "application/json":
            raise ValueError("Groq response mode supports application/json here.")
        config["streaming"] = False
        config.setdefault("model_kwargs", {})["response_format"] = {"type": "json_object"}

    return ChatGroq(**config)


class GeminiChatModel:
    """Small LangChain-compatible adapter around the official google-genai SDK."""

    provider = "gemini"

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
    ):
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise RuntimeError(
                "Gemini is selected but google-genai is not installed. Run: pip install -r requirements.txt"
            ) from exc
        timeout_seconds = max(30, _int_setting("LLM_TIMEOUT_SECONDS", 180))
        self._types = types
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_seconds * 1000),
        )
        self.model = str(model)
        self.temperature = float(temperature)
        self.max_output_tokens = max(1, int(max_output_tokens))

    def bind(self, **kwargs):
        import copy
        cloned = copy.copy(self)
        if kwargs.get("max_tokens") is not None:
            cloned.max_output_tokens = max(1, int(kwargs["max_tokens"]))
        if kwargs.get("max_output_tokens") is not None:
            cloned.max_output_tokens = max(1, int(kwargs["max_output_tokens"]))
        return cloned

    def _config(self):
        thinking_level = (os.getenv("GEMINI_THINKING_LEVEL") or "low").strip().upper()
        if thinking_level not in {"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"}:
            thinking_level = "LOW"
        return self._types.GenerateContentConfig(
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
            thinking_config=self._types.ThinkingConfig(thinking_level=thinking_level),
        )

    @staticmethod
    def _message(response):
        usage = getattr(response, "usage_metadata", None)
        usage_metadata = None
        if usage is not None:
            input_tokens = getattr(usage, "prompt_token_count", 0) or 0
            output_tokens = getattr(usage, "candidates_token_count", 0) or 0
            reported_total = getattr(usage, "total_token_count", 0) or 0
            total_tokens = reported_total or (input_tokens + output_tokens)
            if total_tokens > 0:
                usage_metadata = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                }
        return _ProviderMessage(
            content=str(getattr(response, "text", "") or ""),
            usage_metadata=usage_metadata,
        )

    def invoke(self, prompt: str):
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=self._config(),
        )
        return self._message(response)

    def stream(self, prompt: str):
        for response in self.client.models.generate_content_stream(
            model=self.model,
            contents=prompt,
            config=self._config(),
        ):
            yield self._message(response)


class _ProviderMessage:
    def __init__(self, *, content: str, usage_metadata: dict | None = None):
        self.content = content
        self.usage_metadata = usage_metadata or {}


def _configured_gemini_api_key() -> str:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if api_key:
        return api_key
    try:
        from pathlib import Path
        from dotenv import dotenv_values
        env_file = Path(__file__).resolve().parents[1] / ".env"
        return (dotenv_values(env_file).get("GEMINI_API_KEY") or "").strip()
    except Exception:
        return ""


def is_gemini_ready() -> bool:
    if not _configured_gemini_api_key():
        return False
    try:
        from google import genai  # noqa: F401
        from google.genai import types  # noqa: F401
        return True
    except Exception:
        return False


def get_task_provider(task: str = "default") -> str:
    """Choose Gemini for long-form study generation when configured, else Groq.

    Quiz remains on Groq deliberately. Chat also stays on Groq by default so its
    established low-latency path is not changed by adding a Gemini key.
    """
    task_key = str(task or "default").strip().lower()
    if task_key == "quiz":
        return "groq"
    task_provider_env = {
        "summary": "SUMMARY_PROVIDER",
        "detailed_notes": "DETAILED_NOTES_PROVIDER",
        "lecture_map": "LECTURE_MAP_PROVIDER",
        "chat": "CHAT_PROVIDER",
    }.get(task_key)
    configured = (os.getenv(task_provider_env) or "").strip().lower() if task_provider_env else ""
    if configured in {"groq", "gemini"}:
        return configured

    global_provider = (os.getenv("AI_PROVIDER") or "auto").strip().lower()
    if global_provider in {"groq", "gemini"}:
        return global_provider if task_key in {"summary", "detailed_notes", "lecture_map"} else "groq"
    if global_provider != "auto":
        raise ValueError("AI_PROVIDER must be 'auto', 'groq', or 'gemini'.")
    if task_key in {"summary", "detailed_notes", "lecture_map"} and is_gemini_ready():
        return "gemini"
    return "groq"


def get_task_config(task: str = "default") -> dict[str, str]:
    task_key = str(task or "default").strip().lower()
    provider = get_task_provider(task_key)
    if provider == "gemini":
        model_env = {
            "summary": "GEMINI_SUMMARY_MODEL",
            "detailed_notes": "GEMINI_DETAILED_NOTES_MODEL",
            "lecture_map": "GEMINI_LECTURE_MAP_MODEL",
        }.get(task_key, "GEMINI_MODEL")
        model = (
            os.getenv(model_env)
            or os.getenv("GEMINI_MODEL")
            or "gemini-3.8-flash"
        ).strip()
        return {
            "task": task_key,
            "provider": provider,
            "model": model,
            "reasoning_effort": "low",
        }
    groq_config = get_groq_task_config(task_key)
    return {**groq_config, "provider": "groq"}


def get_gemini_llm(*, task: str = "summary"):
    task_config = get_task_config(task)
    if task_config["provider"] != "gemini":
        raise ValueError(f"Task '{task}' is not configured to use Gemini.")
    api_key = _configured_gemini_api_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing. Add it to the project .env file or server environment."
        )
    return GeminiChatModel(model=task_config["model"], api_key=api_key)


def get_task_llm(*, response_mime_type: str | None = None, task: str = "summary"):
    """Return the configured task provider; existing Groq remains the fallback."""
    provider = get_task_provider(task)
    if provider == "gemini":
        if response_mime_type:
            raise ValueError("Gemini JSON mode is not enabled for this feature path.")
        return get_gemini_llm(task=task)
    return get_groq_llm(response_mime_type=response_mime_type, task=task)


def _http_status_code(exc: Exception) -> int | None:
    for candidate in (exc, getattr(exc, "response", None), getattr(exc, "__cause__", None)):
        if candidate is None:
            continue
        status = getattr(candidate, "status_code", None)
        if status is None:
            status = getattr(candidate, "status", None)
        if status is None:
            status = getattr(candidate, "code", None)
        try:
            if status is not None:
                return int(status)
        except (TypeError, ValueError):
            pass
    return None


def _exception_headers(exc: Exception) -> dict:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or getattr(exc, "headers", None) or {}
    try:
        return {str(key).lower(): value for key, value in headers.items()}
    except AttributeError:
        return {}


def _duration_seconds(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    text = str(value).strip().lower()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass

    # Groq reset headers commonly use values such as "6.2s" or "1m2s".
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", text)
    if not matches:
        return default
    multipliers = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
    return sum(float(amount) * multipliers[unit] for amount, unit in matches)


def _usage_tokens(response: Any) -> int | None:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        total = usage.get("total_tokens")
        if total is not None:
            try:
                parsed_total = max(0, int(total))
                if parsed_total > 0:
                    return parsed_total
            except (TypeError, ValueError):
                pass
        try:
            parsed_total = max(0, int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0)))
            if parsed_total > 0:
                return parsed_total
        except (TypeError, ValueError):
            pass

    metadata = getattr(response, "response_metadata", None)
    if isinstance(metadata, dict):
        usage = metadata.get("token_usage") or metadata.get("usage") or {}
        if isinstance(usage, dict):
            try:
                if usage.get("total_tokens") is not None:
                    return max(0, int(usage["total_tokens"]))
                return max(0, int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0)))
            except (TypeError, ValueError):
                return None
    return None


class _TokenRequestScheduler:
    """One-process FIFO scheduler for Groq requests with rolling token budgets.

    This admits a small, quota-aware number of simultaneous calls in one local
    process. Every in-flight call reserves input + output tokens before admission,
    so concurrency cannot bypass the rolling TPM/RPM budgets. Multi-process use
    requires a shared limiter; local development should run one Uvicorn process.
    """

    def __init__(self, prefix: str = "GROQ"):
        self.prefix = str(prefix or "GROQ").upper()
        self.provider_label = "Gemini" if self.prefix == "GEMINI" else "Groq"
        # These are application-side pacing defaults, not Google's published
        # quota guarantees. Set GEMINI_* to the active project limits shown in AI Studio.
        defaults = {"GROQ": (6000, 180000, 24, 800), "GEMINI": (120000, 1_000_000, 5, 100)}
        tpm_default, tpd_default, rpm_default, rpd_default = defaults.get(self.prefix, defaults["GROQ"])
        self.tpm_budget = _int_setting(f"{self.prefix}_TPM_BUDGET", tpm_default)
        self.tpd_budget = _int_setting(f"{self.prefix}_TPD_BUDGET", tpd_default)
        self.rpm_budget = _int_setting(f"{self.prefix}_RPM_BUDGET", rpm_default)
        self.rpd_budget = _int_setting(f"{self.prefix}_RPD_BUDGET", rpd_default)
        configured_wait = _int_setting(f"{self.prefix}_QUEUE_WAIT_SECONDS", 120)
        self.queue_wait_seconds = min(180, max(30, configured_wait))
        self.max_inflight = min(4, _int_setting(f"{self.prefix}_MAX_INFLIGHT_REQUESTS", 2))
        self._condition = threading.Condition()
        self._minute_usage: deque[dict] = deque()
        self._day_usage: deque[dict] = deque()
        self._minute_requests: deque[dict] = deque()
        self._day_requests: deque[dict] = deque()
        self._next_ticket = 0
        self._serving_ticket = 0
        self._cancelled_tickets: set[int] = set()
        self._in_flight = 0
        self._cooldown_until = 0.0

    @staticmethod
    def estimate_input_tokens(prompt: str) -> int:
        """Estimate tokens without treating UTF-8 bytes as tokenizer tokens.

        The previous byte-based estimate multiplied Devanagari and other
        multibyte scripts by roughly three before applying the character
        heuristic. That made ordinary Hindi prompts appear several times
        larger than they were. This estimate weights ASCII, non-ASCII letters,
        combining marks, punctuation and symbols separately, then adds a
        modest safety factor for tokenizer variance.
        """
        text = str(prompt or "")
        if not text:
            return 1

        ascii_word_chars = 0
        ascii_punctuation = 0
        whitespace = 0
        unicode_letters = 0
        combining_marks = 0
        unicode_symbols = 0
        other_unicode = 0

        for char in text:
            codepoint = ord(char)
            if codepoint < 128:
                if char.isalnum():
                    ascii_word_chars += 1
                elif char.isspace():
                    whitespace += 1
                else:
                    ascii_punctuation += 1
                continue

            category = unicodedata.category(char)
            if category.startswith("L") or category.startswith("N"):
                unicode_letters += 1
            elif category in {"Mn", "Mc", "Me"}:
                combining_marks += 1
            elif category.startswith("S"):
                unicode_symbols += 1
            elif char.isspace():
                whitespace += 1
            else:
                other_unicode += 1

        estimate = (
            ascii_word_chars / 2.5
            + ascii_punctuation / 1.5
            + unicode_letters / 1.5
            + combining_marks / 8.0
            + unicode_symbols * 1.25
            + other_unicode / 2.0
            + whitespace / 6.0
        )
        return max(1, math.ceil(estimate * 1.12))

    def _prune(self, now: float) -> None:
        while self._minute_usage and self._minute_usage[0]["timestamp"] <= now - 60:
            self._minute_usage.popleft()
        while self._day_usage and self._day_usage[0]["timestamp"] <= now - 86400:
            self._day_usage.popleft()
        while self._minute_requests and self._minute_requests[0]["timestamp"] <= now - 60:
            self._minute_requests.popleft()
        while self._day_requests and self._day_requests[0]["timestamp"] <= now - 86400:
            self._day_requests.popleft()
        while self._serving_ticket in self._cancelled_tickets:
            self._cancelled_tickets.remove(self._serving_ticket)
            self._serving_ticket += 1

    @staticmethod
    def _used(items: deque[dict]) -> int:
        return sum(item["tokens"] for item in items)

    @staticmethod
    def _request_count(items: deque[dict]) -> int:
        return len(items)

    def acquire(self, prompt: str, max_output_tokens: int) -> dict:
        reserved_tokens = self.estimate_input_tokens(prompt) + max_output_tokens
        if reserved_tokens > self.tpm_budget:
            raise TokenBudgetError(
                f"This AI request is estimated at {reserved_tokens} tokens, above the configured "
                f"per-minute {self.provider_label} safety budget of {self.tpm_budget}. Reduce the context size or raise the configured {self.prefix}_TPM_BUDGET to match the active provider quota."
            )
        if reserved_tokens > self.tpd_budget:
            raise TokenBudgetError("This AI request is larger than the configured daily token budget.")

        started_waiting = time.monotonic()
        with self._condition:
            ticket = self._next_ticket
            self._next_ticket += 1
            while True:
                now = time.monotonic()
                self._prune(now)
                is_turn = ticket == self._serving_ticket and self._in_flight < self.max_inflight
                if is_turn:
                    daily_used = self._used(self._day_usage)
                    if daily_used + reserved_tokens > self.tpd_budget:
                        self._serving_ticket += 1
                        self._condition.notify_all()
                        raise TokenBudgetError(
                            f"The application's daily {self.provider_label} token safety budget has been reached. "
                            "Try again after the daily window resets."
                        )
                    if self._request_count(self._day_requests) >= self.rpd_budget:
                        self._serving_ticket += 1
                        self._condition.notify_all()
                        raise RequestBudgetError(
                            f"The application's daily {self.provider_label} request safety budget has been reached. "
                            "Try again after the daily request window resets."
                        )

                    cooldown = max(0.0, self._cooldown_until - now)
                    minute_used = self._used(self._minute_usage)
                    minute_requests = self._request_count(self._minute_requests)
                    token_wait = 0.0
                    request_wait = 0.0
                    if minute_used + reserved_tokens > self.tpm_budget and self._minute_usage:
                        token_wait = max(0.05, self._minute_usage[0]["timestamp"] + 60 - now)
                    if minute_requests >= self.rpm_budget and self._minute_requests:
                        request_wait = max(0.05, self._minute_requests[0]["timestamp"] + 60 - now)

                    if cooldown <= 0 and token_wait <= 0 and request_wait <= 0:
                        reservation = {"timestamp": now, "tokens": reserved_tokens}
                        self._minute_usage.append(reservation)
                        self._day_usage.append(reservation)
                        self._minute_requests.append(reservation)
                        self._day_requests.append(reservation)
                        self._in_flight += 1
                        self._serving_ticket += 1
                        self._condition.notify_all()
                        return reservation

                    wait_for = max(cooldown, token_wait, request_wait, 0.25 if not self._minute_usage else 0.0)
                else:
                    wait_for = 0.25

                if time.monotonic() - started_waiting >= self.queue_wait_seconds:
                    self._cancelled_tickets.add(ticket)
                    self._prune(time.monotonic())
                    self._condition.notify_all()
                    raise GenerationQueueBusy("The AI generation queue is busy. Please retry in a moment.")
                self._condition.wait(timeout=min(wait_for, 5.0))

    def finish(self, reservation: dict, *, actual_tokens: int | None = None,
               error: Exception | None = None) -> None:
        status = _http_status_code(error) if error is not None else None
        headers = _exception_headers(error) if error is not None else {}
        with self._condition:
            if actual_tokens is not None:
                reservation["tokens"] = max(0, actual_tokens)
            elif status in {400, 401, 403, 404}:
                reservation["tokens"] = 0

            if status == 429:
                reservation["tokens"] = 0
                delay = _duration_seconds(headers.get("retry-after"))
                if delay is None:
                    delay = _duration_seconds(headers.get("x-ratelimit-reset-tokens"))
                if delay is None:
                    delay = _duration_seconds(headers.get("x-ratelimit-reset-requests"))
                if delay is None:
                    delay = 5.0
                self._cooldown_until = max(self._cooldown_until, time.monotonic() + min(delay, 86_400.0))

            self._in_flight = max(0, self._in_flight - 1)
            self._condition.notify_all()

    @contextmanager
    def scheduled(self, prompt: str, max_output_tokens: int):
        reservation = self.acquire(prompt, max_output_tokens)
        try:
            yield reservation
        except BaseException as exc:
            self.finish(reservation, error=exc)
            raise
        else:
            self.finish(reservation)


class _DatabaseTokenRequestScheduler:
    """Database-coordinated FIFO limiter shared by Cloud Run instances.

    This scheduler is selected when the application uses PostgreSQL. The database
    provides the single admission lock, durable rolling usage windows, a shared
    quota-aware in-flight limit, and provider cooldown state for every instance using one key.
    """

    def __init__(self):
        self.prefix = "GROQ"
        self.provider_label = "Groq"
        self.tpm_budget = _int_setting("GROQ_TPM_BUDGET", 6000)
        self.tpd_budget = _int_setting("GROQ_TPD_BUDGET", 180000)
        self.rpm_budget = _int_setting("GROQ_RPM_BUDGET", 24)
        self.rpd_budget = _int_setting("GROQ_RPD_BUDGET", 800)
        self.max_inflight = min(4, _int_setting("GROQ_MAX_INFLIGHT_REQUESTS", 2))
        self.queue_wait_seconds = _int_setting("GROQ_QUEUE_WAIT_SECONDS", 600)
        timeout = _int_setting("LLM_TIMEOUT_SECONDS", 180)
        self.lease_seconds = max(300, timeout * 2 + 60)

    estimate_input_tokens = staticmethod(_TokenRequestScheduler.estimate_input_tokens)

    def acquire(self, prompt: str, max_output_tokens: int) -> dict:
        from storage.groq_limiter import create_waiting_slot, try_acquire_slot, cancel_slot

        reserved = self.estimate_input_tokens(prompt) + max_output_tokens
        if reserved > self.tpm_budget:
            raise TokenBudgetError(
                f"This AI request is estimated at {reserved} tokens, above the configured "
                f"per-minute {self.provider_label} safety budget of {self.tpm_budget}. Reduce the context size or raise the configured {self.prefix}_TPM_BUDGET to match the active provider quota."
            )
        if reserved > self.tpd_budget:
            raise TokenBudgetError("This AI request is larger than the configured daily token budget.")

        request_id = create_waiting_slot(reserved)
        started = time.monotonic()
        try:
            while True:
                admitted, wait_for, error = try_acquire_slot(
                    request_id,
                    tpm=self.tpm_budget,
                    tpd=self.tpd_budget,
                    rpm=self.rpm_budget,
                    rpd=self.rpd_budget,
                    lease_seconds=self.lease_seconds,
                    max_inflight=self.max_inflight,
                )
                if admitted:
                    return {"request_id": request_id, "tokens": reserved, "timestamp": time.time()}
                if error:
                    low = error.lower()
                    if "reservation is no longer active" in low:
                        raise GenerationQueueBusy("The shared Groq queue reservation expired. The background job can be retried safely.")
                    if "request safety budget" in low:
                        raise RequestBudgetError(error)
                    raise TokenBudgetError(error)
                if time.monotonic() - started >= self.queue_wait_seconds:
                    raise GenerationQueueBusy(
                        "The shared AI generation queue is still processing earlier requests. "
                        "Your background job can be retried safely."
                    )
                time.sleep(max(0.2, min(wait_for, 2.0)))
        except BaseException:
            cancel_slot(request_id)
            raise

    def finish(self, reservation: dict, *, actual_tokens: int | None = None,
               error: Exception | None = None) -> None:
        from storage.groq_limiter import finish_slot

        status = _http_status_code(error) if error is not None else None
        headers = _exception_headers(error) if error is not None else {}
        cooldown = 0.0
        if status == 429:
            cooldown = _duration_seconds(headers.get("retry-after"))
            if cooldown is None:
                cooldown = _duration_seconds(headers.get("x-ratelimit-reset-tokens"))
            if cooldown is None:
                cooldown = _duration_seconds(headers.get("x-ratelimit-reset-requests"))
            if cooldown is None:
                cooldown = 5.0
        if actual_tokens is None and error is None:
            actual_tokens = reservation.get("tokens")
        finish_slot(
            reservation["request_id"],
            actual_tokens=actual_tokens,
            status_code=status,
            cooldown_seconds=cooldown,
        )

    @contextmanager
    def scheduled(self, prompt: str, max_output_tokens: int):
        reservation = self.acquire(prompt, max_output_tokens)
        try:
            yield reservation
        except BaseException as exc:
            self.finish(reservation, error=exc)
            raise
        else:
            self.finish(reservation)


def _build_token_scheduler():
    try:
        from storage.database import postgres_enabled
        if postgres_enabled() and os.getenv("GROQ_DISTRIBUTED_LIMITER", "1") == "1":
            return _DatabaseTokenRequestScheduler()
    except Exception:
        # Import/configuration fallbacks preserve lightweight local test usage.
        pass
    return _TokenRequestScheduler()


_TOKEN_SCHEDULER = _build_token_scheduler()
_GEMINI_TOKEN_SCHEDULER = _TokenRequestScheduler(prefix="GEMINI")


def _scheduler_for_model(llm):
    return _GEMINI_TOKEN_SCHEDULER if getattr(llm, "provider", "groq") == "gemini" else _TOKEN_SCHEDULER


def estimate_input_tokens(prompt: str) -> int:
    """Return the same prompt-token estimate used by the active Groq limiter."""
    return _TOKEN_SCHEDULER.estimate_input_tokens(prompt)


def get_groq_token_budget() -> int:
    """Return the configured Groq per-minute token safety budget."""
    return int(_TOKEN_SCHEDULER.tpm_budget)


def get_task_token_budget(task: str = "default") -> int:
    """Return the per-minute safety budget for the provider selected for a task."""
    provider = get_task_provider(task)
    scheduler = _GEMINI_TOKEN_SCHEDULER if provider == "gemini" else _TOKEN_SCHEDULER
    return int(scheduler.tpm_budget)


def prompt_fits_token_budget(
    prompt: str,
    max_output_tokens: int,
    *,
    safety_margin: int | None = None,
    task: str = "default",
) -> bool:
    """Check the complete prompt against the selected provider's token reservation rule."""
    try:
        output_limit = max(1, int(max_output_tokens))
    except (TypeError, ValueError):
        output_limit = DEFAULT_MAX_OUTPUT_TOKENS
    provider = get_task_provider(task)
    if safety_margin is None:
        setting = "GEMINI_PROMPT_TOKEN_SAFETY_MARGIN" if provider == "gemini" else "GROQ_PROMPT_TOKEN_SAFETY_MARGIN"
        safety_margin = _int_setting(setting, 250)
    required = estimate_input_tokens(prompt) + output_limit + max(0, int(safety_margin))
    return required <= get_task_token_budget(task)


def _model_with_output_limit(llm, max_output_tokens: int):
    # Use LangChain's actual bind implementation when available. Avoid dynamic
    # Mock.bind attributes so unit tests and custom lightweight adapters work.
    bind_method = getattr(type(llm), "bind", None)
    if callable(bind_method):
        return llm.bind(max_tokens=max_output_tokens)
    return llm


def invoke_with_retry(llm, prompt: str, *, max_attempts: int = 3,
                      base_delay: float = 1.0, max_delay: float = 8.0,
                      max_output_tokens: int | None = None, on_token=None):
    """Invoke through the correct provider queue; stream to an optional partial-output callback."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    output_limit = max_output_tokens or _int_setting(
        "GROQ_DEFAULT_MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS
    )
    if output_limit < 1:
        raise ValueError("max_output_tokens must be at least 1")

    scheduler = _scheduler_for_model(llm)
    request_model = _model_with_output_limit(llm, output_limit)
    retryable_statuses = {408, 409, 425, 429, 500, 502, 503, 504}
    for attempt in range(1, max_attempts + 1):
        emitted = False
        try:
            with scheduler.scheduled(prompt, output_limit) as reservation:
                if on_token is None or not callable(getattr(request_model, "stream", None)):
                    response = request_model.invoke(prompt)
                    actual_tokens = _usage_tokens(response)
                    if actual_tokens is not None:
                        reservation["tokens"] = max(0, actual_tokens)
                    return response

                pieces = []
                final_usage = None
                for chunk in request_model.stream(prompt):
                    piece = stream_chunk_text(chunk)
                    if piece:
                        pieces.append(piece)
                        emitted = True
                        on_token(piece)
                    usage = _usage_tokens(chunk)
                    if usage is not None:
                        final_usage = usage
                return _ProviderMessage(
                    content="".join(pieces),
                    usage_metadata={"total_tokens": final_usage} if final_usage is not None else {},
                )
        except Exception as exc:
            status = _http_status_code(exc)
            class_name = exc.__class__.__name__.lower()
            transient_transport = any(
                marker in class_name
                for marker in ("timeout", "connection", "connect", "temporarilyunavailable")
            )
            error_text = str(exc).lower()
            daily_quota_error = any(marker in error_text for marker in (
                "tokens per day", "daily token", "per-day token", "daily quota", "requests per day", "tpd", "rpd"
            ))
            retryable = (status in retryable_statuses or transient_transport or isinstance(
                exc, (TimeoutError, ConnectionError)
            )) and not daily_quota_error
            # Once tokens have been displayed, retrying could duplicate partial text.
            if emitted or not retryable or attempt >= max_attempts:
                raise

            headers = _exception_headers(exc)
            delay = _duration_seconds(headers.get("retry-after"))
            if delay is None:
                delay = _duration_seconds(headers.get("x-ratelimit-reset-tokens"))
            if delay is None:
                delay = _duration_seconds(headers.get("x-ratelimit-reset-requests"))
            if delay is None:
                delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
            if status != 429:
                time.sleep(min(delay, max_delay))


def stream_with_budget(llm, prompt: str, *, max_output_tokens: int = 900):
    """Yield streamed chunks under the shared token queue, retrying pre-output 429s."""
    request_model = _model_with_output_limit(llm, max_output_tokens)
    scheduler = _scheduler_for_model(llm)
    for attempt in range(1, 3):
        reservation = scheduler.acquire(prompt, max_output_tokens)
        iterator = iter(request_model.stream(prompt))
        try:
            first_chunk = next(iterator)
        except StopIteration:
            scheduler.finish(reservation)
            return
        except Exception as exc:
            scheduler.finish(reservation, error=exc)
            if _http_status_code(exc) == 429 and attempt < 2:
                continue
            raise

        stream_error = None
        try:
            usage = _usage_tokens(first_chunk)
            if usage is not None:
                reservation["tokens"] = max(0, usage)
            yield first_chunk
            for chunk in iterator:
                usage = _usage_tokens(chunk)
                if usage is not None:
                    reservation["tokens"] = max(0, usage)
                yield chunk
        except BaseException as exc:
            stream_error = exc
            raise
        finally:
            scheduler.finish(reservation, error=stream_error)
        return


def response_text(message: Any) -> str:
    if isinstance(message, str):
        return message.strip()

    content = getattr(message, "content", None)

    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        text_parts = []
        for part in content:
            if isinstance(part, str):
                text_parts.append(part)
            elif isinstance(part, dict):
                if part.get("type") in {"text", "output_text"}:
                    value = part.get("text")
                    if isinstance(value, str):
                        text_parts.append(value)
            else:
                value = getattr(part, "text", None)
                if isinstance(value, str):
                    text_parts.append(value)

        result = "".join(text_parts).strip()
        if result:
            return result

    text_value = getattr(message, "text", None)
    if isinstance(text_value, str):
        return text_value.strip()
    return ""


def stream_chunk_text(message: Any) -> str:
    """Extract streamed text without trimming whitespace at chunk boundaries."""
    if isinstance(message, str):
        return message

    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts = []
        for part in content:
            if isinstance(part, str):
                text_parts.append(part)
            elif isinstance(part, dict):
                if part.get("type") in {"text", "output_text"}:
                    value = part.get("text")
                    if isinstance(value, str):
                        text_parts.append(value)
            else:
                value = getattr(part, "text", None)
                if isinstance(value, str):
                    text_parts.append(value)
        return "".join(text_parts)

    text_value = getattr(message, "text", None)
    return text_value if isinstance(text_value, str) else ""
