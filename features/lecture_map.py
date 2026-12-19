"""Reusable, lecture-wide evidence map shared by Summary and Detailed Notes."""
from __future__ import annotations

import os
import time

from core.llm import get_task_llm, invoke_with_retry, prompt_fits_token_budget, response_text
from features.chunk_selector import select_detailed_notes_chunks

LECTURE_MAP_VERSION = "shared-lecture-evidence-map-v3-validated-evidence-ids"


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def lecture_map_input_char_count(docs, *, dense_retriever=None, bm25_retriever=None) -> int:
    selected = select_detailed_notes_chunks(
        docs,
        dense_retriever=dense_retriever,
        bm25_retriever=bm25_retriever,
    )
    total = 0
    for doc in selected:
        total += len(doc.page_content or "") + 180
    return total


def lecture_map_is_eligible(docs, *, dense_retriever=None, bm25_retriever=None) -> bool:
    """Avoid a single-call map if selected evidence is too large; share the cached ranking."""
    return lecture_map_input_char_count(
        docs,
        dense_retriever=dense_retriever,
        bm25_retriever=bm25_retriever,
    ) <= _bounded_int(
        "GEMINI_MAP_MAX_INPUT_CHARS", 200_000, 20_000, 800_000
    )


def _source_label(doc, index: int) -> str:
    metadata = getattr(doc, "metadata", {}) or {}
    source = metadata.get("filename") or metadata.get("source") or "Lecture transcript"
    details = [f"Evidence {index:03d}", str(source)]
    chunk_id = metadata.get("document_chunk", metadata.get("chunk_id"))
    if chunk_id is not None:
        details.append(f"chunk {chunk_id}")
    timestamp = metadata.get("start_time_str") or metadata.get("timestamp")
    if timestamp:
        details.append(f"time {timestamp}")
    page = metadata.get("page_number")
    if page is not None:
        details.append(f"page {page}")
    slide = metadata.get("slide_number")
    if slide is not None:
        details.append(f"slide {slide}")
    return " | ".join(details)


def build_lecture_map(
    docs,
    *,
    dense_retriever=None,
    bm25_retriever=None,
    on_progress=None,
    on_partial=None,
) -> str:
    """Create one comprehensive, source-labelled evidence map for both outputs."""
    if not docs:
        raise ValueError("No lecture content is available to prepare the shared evidence map.")

    started = time.perf_counter()
    selected = select_detailed_notes_chunks(
        docs,
        dense_retriever=dense_retriever,
        bm25_retriever=bm25_retriever,
    )
    max_chars = _bounded_int("GEMINI_MAP_MAX_INPUT_CHARS", 200_000, 20_000, 800_000)
    context_parts = []
    valid_evidence_ids = set()
    current_chars = 0
    for index, doc in enumerate(selected, start=1):
        body = (doc.page_content or "").strip()
        if not body:
            continue
        part = f"[{_source_label(doc, index)}]\n{body}"
        valid_evidence_ids.add(f"Evidence {index:03d}")
        current_chars += len(part) + 2
        if current_chars > max_chars:
            raise ValueError(
                "This lecture's selected evidence exceeds GEMINI_MAP_MAX_INPUT_CHARS. "
                "Increase that setting only if the active Gemini model and account quota support it."
            )
        context_parts.append(part)

    if not context_parts:
        raise ValueError("The lecture contains no readable text for the shared evidence map.")

    prompt = f"""You are preparing a source-grounded evidence map for a university study assistant.
Read every evidence excerpt below. Build one comprehensive, well-organized reference map that can be reused to create both a concise lecture summary and detailed study notes.

ACCURACY RULES
- Use only facts contained in the evidence. Do not add outside knowledge or fill gaps.
- Preserve distinct definitions, technical terms, formulas, symbols, values, assumptions, procedures, algorithms, examples, comparisons, exceptions, limitations and lecturer emphasis.
- Keep source identifiers (Evidence number, chunk, timestamp, page or slide) beside the claims they support. Do not invent source identifiers.
- Preserve the lecture's progression from beginning to end. Group related ideas, but do not merge different concepts into one vague statement.
- Remove filler, speech disfluencies and repeated wording, but never remove unique academic information.
- When evidence conflicts, record the conflict and identify the respective source labels.
- Mark unclear or incomplete explanations as "Not specified in the supplied evidence" instead of guessing.

OUTPUT STRUCTURE
# Shared Lecture Evidence Map
## Lecture Topic and Learning Flow
## Core Concepts and Definitions
## Detailed Concept Explanations
## Formulas, Algorithms and Procedures
## Worked Examples and Applications
## Comparisons, Advantages, Limitations and Exceptions
## Important Values, Assumptions and Lecturer Emphasis
## Source Coverage and Unresolved Points

Keep the map sufficiently detailed for downstream notes. Avoid generic introductory filler. Output Markdown only.

--- COMPLETE SELECTED LECTURE EVIDENCE ---
{chr(10).join(context_parts)}

--- SHARED LECTURE EVIDENCE MAP ---"""

    if on_progress:
        on_progress("Preparing the shared lecture evidence map", 25)
    output_tokens = _bounded_int("GEMINI_MAP_OUTPUT_TOKENS", 7000, 2000, 16000)
    if not prompt_fits_token_budget(prompt, output_tokens, task="lecture_map"):
        from core.llm import TokenBudgetError
        raise TokenBudgetError(
            "The shared lecture evidence map is larger than the configured Gemini request budget. "
            "The application will use the provider-aware multi-batch fallback instead."
        )
    mapped = response_text(invoke_with_retry(
        get_task_llm(task="lecture_map"),
        prompt,
        max_output_tokens=output_tokens,
        on_token=on_partial,
    )).strip()
    if not mapped:
        raise RuntimeError("The AI returned an empty shared lecture evidence map.")
    from features.source_traceability import validate_evidence_references
    mapped = validate_evidence_references(mapped, "\n".join(f"[{item}]" for item in valid_evidence_ids))
    print(
        f"[PERF] Shared lecture map: selected={len(selected)}/{len(docs)}, "
        f"input_chars={current_chars}, output_chars={len(mapped)}, "
        f"elapsed={time.perf_counter() - started:.2f}s"
    )
    return mapped
