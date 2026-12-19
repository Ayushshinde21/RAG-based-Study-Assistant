"""Small source-reference validators for generated lecture study materials."""
from __future__ import annotations

import logging
import re

LOGGER = logging.getLogger(__name__)
_EVIDENCE_ID = re.compile(r"\[\s*Evidence\s+(\d{1,6})(?:\s*\|[^\]]*)?\s*\]", re.IGNORECASE)
_SOURCE_EVIDENCE_ID = re.compile(r"\bEvidence\s+(\d{1,6})\b", re.IGNORECASE)


def validate_evidence_references(generated_text: str, source_text: str) -> str:
    """Remove generated [Evidence N] citations that do not exist in source text.

    This verifies identifier existence, not whether the cited excerpt semantically
    supports the nearby statement. That remains a model/prompt and human-review task.
    """
    output = str(generated_text or "")
    source = str(source_text or "")
    valid = {match.group(1).lstrip("0") or "0" for match in _SOURCE_EVIDENCE_ID.finditer(source)}
    if not valid:
        cleaned, removed = _EVIDENCE_ID.subn("", output)
    else:
        removed_count = 0

        def replace(match: re.Match[str]) -> str:
            nonlocal removed_count
            identifier = match.group(1).lstrip("0") or "0"
            if identifier in valid:
                return match.group(0)
            removed_count += 1
            return ""

        cleaned = _EVIDENCE_ID.sub(replace, output)
        removed = removed_count
    if removed:
        LOGGER.warning("Removed %s unsupported Evidence citation reference(s) from generated study material", removed)
    return cleaned
