"""Lazy, configurable CrossEncoder reranking with fail-open behavior."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from langchain_core.documents import Document

LOGGER = logging.getLogger(__name__)
_MODEL = None
_MODEL_LOAD_FAILED = False
_MODEL_LOCK = threading.Lock()


def _enabled() -> bool:
    return os.getenv("RERANKER_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


def _get_model():
    global _MODEL, _MODEL_LOAD_FAILED
    if not _enabled() or _MODEL_LOAD_FAILED:
        return None
    if _MODEL is None:
        with _MODEL_LOCK:
            if _MODEL is None and not _MODEL_LOAD_FAILED:
                try:
                    from sentence_transformers import CrossEncoder

                    model_name = os.getenv(
                        "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
                    ).strip()
                    device = os.getenv("RERANKER_DEVICE", "cpu").strip() or "cpu"
                    _MODEL = CrossEncoder(model_name, device=device)
                    LOGGER.info("Loaded RAG reranker model %s on %s", model_name, device)
                except Exception:
                    # A failed model load is sticky for this process. Retrieval
                    # remains usable through hybrid RRF; restart after fixing the
                    # model/dependency configuration to retry initialization.
                    _MODEL_LOAD_FAILED = True
                    LOGGER.exception("Could not load the RAG reranker; disabling it for this process")
                    raise
    return _MODEL


def _configured_min_score() -> float | None:
    raw = os.getenv("RERANKER_MIN_SCORE", "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        LOGGER.warning("Ignoring invalid RERANKER_MIN_SCORE=%r", raw)
        return None


def _score_value(value: Any) -> float:
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, (list, tuple)):
        value = value[0] if value else 0.0
    return float(value)


def rerank_with_scores(
    query: str,
    docs: list[Document],
    top_n: int = 5,
) -> list[tuple[float | None, Document]]:
    """Return score/document pairs; preserve candidate order if the model fails.

    ``RERANKER_MIN_SCORE`` is intentionally opt-in. CrossEncoder score scales
    differ by model and must be calibrated on real lecture questions before a
    production cutoff is enabled.
    """
    docs = list(docs or [])
    if not docs or top_n <= 0:
        return []
    fallback = [(None, doc) for doc in docs[:top_n]]

    try:
        model = _get_model()
        if model is None:
            return fallback
        pairs = [(query, doc.page_content or "") for doc in docs]
        batch_size_raw = os.getenv("RERANKER_BATCH_SIZE", "16")
        try:
            batch_size = max(1, min(64, int(batch_size_raw)))
        except (TypeError, ValueError):
            batch_size = 16
        try:
            scores = model.predict(pairs, batch_size=batch_size, show_progress_bar=False)
        except TypeError:
            scores = model.predict(pairs)
        scored = [(_score_value(score), doc) for score, doc in zip(scores, docs)]
        scored.sort(key=lambda item: item[0], reverse=True)

        minimum = _configured_min_score()
        if minimum is not None:
            scored = [item for item in scored if item[0] >= minimum]
        return scored[:top_n]
    except Exception as exc:
        LOGGER.warning("Reranker unavailable; preserving hybrid RRF order: %s", exc)
        return fallback


def rerank(query: str, docs: list[Document], top_n: int = 5) -> list[Document]:
    """Compatibility wrapper returning only ranked documents."""
    return [doc for _, doc in rerank_with_scores(query, docs, top_n=top_n)]


def warmup_reranker() -> bool:
    """Explicitly load and warm the reranker without making indexing depend on it."""
    try:
        model = _get_model()
        if model is None:
            return False
        model.predict([("lecture retrieval", "A lecture passage about retrieval.")])
        return True
    except Exception:
        # A bad model cache/device should not stop lecture indexing; chat falls
        # back to the RRF candidate order and logs the failure when reranking.
        LOGGER.exception("Reranker warmup failed")
        return False
