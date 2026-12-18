"""Low-cost, rule-based query contextualization for follow-up questions.

This module does not call an LLM. It only adds a bounded slice of the current
conversation to retrieval queries when the student's message contains a clear
follow-up reference. The original question remains unchanged for answer
composition and chat-history persistence.
"""

from __future__ import annotations

import re
from typing import Iterable

_FOLLOW_UP_PATTERNS = (
    # English references and common follow-up formulations.
    r"\b(it|its|they|them|their|this|that|these|those|same|former|latter)\b",
    r"\b(first|second|third|fourth|last)\s+(one|method|point|step|approach|option|reason|example)\b",
    r"\b(again|further|elaborate|continue|repeat|clarify)\b",
    r"\b(what about|how about|why is that|how does that|can you expand)\b",
    # Hindi and Hinglish written in Devanagari or Latin script.
    r"\b(isko|usko|isse|usse|iska|uska|iski|uski|yeh|ye|woh|vo|unko|unka)\b",
    r"\b(dusra|dusri|doosra|doosri|pehla|pehli|teesra|teesri)\b",
    r"\b(dobara|dubaara|phir se|aur batao|aur samjhao|samjhao|samjha[o]?|kyun)\b",
    r"(इसे|इसका|इसकी|उसका|उसकी|वह|यह|दोबारा|फिर से|समझाओ|और बताओ|दूसरा|दूसरी)",
)
_FOLLOW_UP_RE = re.compile("|".join(f"(?:{pattern})" for pattern in _FOLLOW_UP_PATTERNS), re.IGNORECASE)


def _message_role_and_content(message) -> tuple[str, str]:
    role = getattr(message, "type", None) or getattr(message, "role", "")
    content = getattr(message, "content", "")
    role = str(role).lower()
    if role in {"human", "user", "student"}:
        role = "student"
    elif role in {"ai", "assistant"}:
        role = "assistant"
    return role, str(content or "").strip()


def _compact(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip() + "…"


def rewrite_follow_up_query(
    query: str,
    messages: Iterable[object] | None,
    *,
    max_context_chars: int = 1_200,
) -> str:
    """Return a self-contained retrieval query when the question is referential.

    Ordinary standalone questions pass through unchanged. The added context is
    bounded to the most recent student question and assistant explanation.
    """
    original = str(query or "").strip()
    if not original or not messages or not _FOLLOW_UP_RE.search(original):
        return original

    recent_student = ""
    recent_assistant = ""
    for message in reversed(list(messages)):
        role, content = _message_role_and_content(message)
        if not content:
            continue
        if role == "assistant" and not recent_assistant:
            recent_assistant = content
        elif role == "student" and not recent_student:
            recent_student = content
        if recent_student and recent_assistant:
            break

    if not recent_student and not recent_assistant:
        return original

    context_budget = max(300, int(max_context_chars))
    question_context = _compact(recent_student, min(260, context_budget // 4))
    answer_context = _compact(recent_assistant, context_budget - len(question_context))

    parts = [f"Current follow-up question: {original}"]
    if question_context:
        parts.append(f"Previous student question: {question_context}")
    if answer_context:
        parts.append(f"Previous assistant explanation: {answer_context}")
    return "\n".join(parts)
