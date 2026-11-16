
import os
import time
from typing import Any

from langchain_groq import ChatGroq

MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


def get_groq_llm(*, response_mime_type: str | None = None) -> ChatGroq:
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise ValueError(
            "GROQ_API_KEY not found. Add your Groq API key to .env."
        )

    timeout = max(30, int(os.getenv("LLM_TIMEOUT_SECONDS", "180")))
    config: dict[str, Any] = {
        "model": MODEL_NAME,
        "api_key": api_key,
        "temperature": 0.2,
        "max_retries": 1,
        "timeout": timeout,
    }

    # Groq documents that GPT-OSS does not accept reasoning_format. For those
    # models, explicitly suppress the separate reasoning field instead.
    if MODEL_NAME.startswith("openai/gpt-oss"):
        reasoning_effort = os.getenv("GROQ_REASONING_EFFORT", "medium").strip().lower()
        if reasoning_effort not in {"low", "medium", "high"}:
            raise ValueError("GROQ_REASONING_EFFORT must be low, medium, or high for GPT-OSS models.")
        config["reasoning_effort"] = reasoning_effort
        config["model_kwargs"] = {"include_reasoning": False}
    else:
        config["reasoning_format"] = "hidden"

    if response_mime_type:
        if response_mime_type != "application/json":
            raise ValueError(
                "Groq response mode supports application/json here."
            )

        config["streaming"] = False
        config.setdefault("model_kwargs", {})["response_format"] = {
            "type": "json_object"
        }

    return ChatGroq(**config)



def _http_status_code(exc: Exception) -> int | None:
    for candidate in (exc, getattr(exc, "response", None), getattr(exc, "__cause__", None)):
        if candidate is None:
            continue
        status = getattr(candidate, "status_code", None)
        if status is None:
            status = getattr(candidate, "status", None)
        try:
            if status is not None:
                return int(status)
        except (TypeError, ValueError):
            pass
    return None


def invoke_with_retry(llm, prompt: str, *, max_attempts: int = 3,
                      base_delay: float = 1.0, max_delay: float = 8.0):
    """Invoke an LLM with bounded retries for transient transport/provider errors."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    retryable_statuses = {408, 409, 425, 429, 500, 502, 503, 504}
    for attempt in range(1, max_attempts + 1):
        try:
            return llm.invoke(prompt)
        except Exception as exc:
            status = _http_status_code(exc)
            class_name = exc.__class__.__name__.lower()
            transient_transport = any(
                marker in class_name
                for marker in ("timeout", "connection", "connect", "temporarilyunavailable")
            )
            retryable = status in retryable_statuses or transient_transport or isinstance(
                exc, (TimeoutError, ConnectionError)
            )
            if not retryable or attempt >= max_attempts:
                raise

            headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
            retry_after = headers.get("retry-after") or headers.get("Retry-After")
            try:
                delay = min(max(float(retry_after), 0.0), max_delay) if retry_after is not None else None
            except (TypeError, ValueError):
                delay = None
            if delay is None:
                delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
            time.sleep(delay)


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
    """Extract text from one streaming chunk without trimming its whitespace.

    Leading spaces are meaningful in streamed language-model output: stripping
    each chunk separately joins words that arrived in adjacent chunks.
    """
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
