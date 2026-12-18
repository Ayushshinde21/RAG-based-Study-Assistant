"""Lazy, configurable multilingual cross-encoder reranking."""

from __future__ import annotations

import logging
import math
import os
import threading
from typing import Any

from langchain_core.documents import Document

LOGGER = logging.getLogger(__name__)
DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
_model: Any | None = None
_model_name: str | None = None
_model_lock = threading.Lock()


def _configured_threshold() -> float | None:
    raw_value = os.getenv("RERANKER_MIN_SCORE", "").strip()
    if not raw_value:
        return None
    try:
        threshold = float(raw_value)
        if not math.isfinite(threshold):
            raise ValueError
        return threshold
    except ValueError as exc:
        raise ValueError("RERANKER_MIN_SCORE must be a finite number or empty to disable the threshold.") from exc


def _get_model():
    global _model, _model_name
    model_name = (os.getenv("RERANKER_MODEL") or DEFAULT_RERANKER_MODEL).strip()
    if not model_name:
        raise ValueError("RERANKER_MODEL cannot be empty.")
    if _model is not None and _model_name == model_name:
        return _model

    with _model_lock:
        if _model is not None and _model_name == model_name:
            return _model
        from sentence_transformers import CrossEncoder

        device = (os.getenv("RERANKER_DEVICE") or os.getenv("EMBEDDING_DEVICE") or "cpu").strip()
        max_length = max(64, min(2048, int(os.getenv("RERANKER_MAX_LENGTH", "512"))))
        loaded = CrossEncoder(model_name, device=device, max_length=max_length)
        _model = loaded
        _model_name = model_name
        LOGGER.info("Loaded reranker model %s on %s", model_name, device)
        return _model


def warmup() -> None:
    """Explicitly load the reranker when deployment warmup is requested."""
    _get_model()


def rerank(
    query: str,
    docs: list[Document],
    top_n: int = 5,
    min_score: float | None = None,
) -> list[Document]:
    """Score query-document pairs, sort them, and optionally apply a cutoff.

    Thresholding is configurable because cross-encoder score distributions vary
    by model. Leave RERANKER_MIN_SCORE empty until it has been calibrated on the
    project's multilingual/unanswerable evaluation set.
    """
    if not docs:
        return []
    if not str(query or "").strip():
        return []

    model = _get_model()
    pairs = [(query, doc.page_content) for doc in docs]
    raw_scores = model.predict(pairs, show_progress_bar=False)
    scores = [float(score.item() if hasattr(score, "item") else score) for score in raw_scores]

    scored_docs = sorted(
        zip(scores, docs),
        key=lambda item: item[0],
        reverse=True,
    )

    threshold = _configured_threshold() if min_score is None else min_score
    if threshold is not None:
        scored_docs = [item for item in scored_docs if item[0] >= float(threshold)]

    selected = scored_docs[: max(0, int(top_n))]
    result: list[Document] = []
    for score, doc in selected:
        doc.metadata = dict(doc.metadata or {})
        doc.metadata["reranker_score"] = score
        result.append(doc)

    LOGGER.info(
        "Reranked %d candidates to %d results (threshold=%s)",
        len(docs), len(result), threshold,
    )
    return result
