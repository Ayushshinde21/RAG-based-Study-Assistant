"""Resilient dense + BM25 retrieval with weighted Reciprocal Rank Fusion."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from langchain_core.documents import Document

LOGGER = logging.getLogger(__name__)


def _document_identity(doc: Document) -> tuple:
    """Identify a passage without collapsing identical text from different sources."""
    metadata = doc.metadata or {}
    return (
        doc.page_content,
        metadata.get("source"),
        metadata.get("filename"),
        metadata.get("page_number"),
        metadata.get("slide_number"),
        metadata.get("start_time_str"),
        metadata.get("document_chunk", metadata.get("chunk_id")),
    )


def _deduplication_identity(doc: Document) -> tuple:
    """Collapse exact duplicate text within one source while preserving provenance."""
    metadata = doc.metadata or {}
    source = metadata.get("document_id") or metadata.get("filename") or metadata.get("source")
    location = (
        metadata.get("page_number"),
        metadata.get("slide_number"),
        metadata.get("start_time_str"),
    )
    text = unicodedata.normalize("NFKC", str(doc.page_content or ""))
    text = re.sub(r"\s+", " ", text).strip().casefold()
    return source, location, text


def _deduplicate_documents(docs: list[Document]) -> list[Document]:
    seen: set[tuple] = set()
    result: list[Document] = []
    for doc in docs:
        key = _deduplication_identity(doc)
        if key in seen:
            continue
        seen.add(key)
        result.append(doc)
    return result


def reciprocal_rank_fusion(
    dense_results: list[Document],
    bm25_results: list[Document],
    k: int = 60,
    *,
    dense_weight: float = 1.0,
    bm25_weight: float = 1.0,
) -> list[Document]:
    """Fuse dense and keyword rankings; a document ranked by both is promoted."""
    if k < 1:
        raise ValueError("RRF rank constant must be at least 1.")
    if dense_weight < 0 or bm25_weight < 0:
        raise ValueError("RRF weights cannot be negative.")

    scores: dict[tuple, float] = {}
    doc_map: dict[tuple, Document] = {}
    first_seen: dict[tuple, int] = {}
    order = 0

    for weight, results in ((dense_weight, dense_results or []), (bm25_weight, bm25_results or [])):
        for rank, doc in enumerate(results):
            key = _document_identity(doc)
            scores[key] = scores.get(key, 0.0) + weight / (k + rank + 1)
            doc_map[key] = doc
            if key not in first_seen:
                first_seen[key] = order
                order += 1

    sorted_keys = sorted(scores, key=lambda key: (-scores[key], first_seen[key]))
    return _deduplicate_documents([doc_map[key] for key in sorted_keys])


def _invoke(retriever: Any, query: str, label: str) -> list[Document]:
    if retriever is None:
        return []
    invoke = getattr(retriever, "invoke", None)
    if not callable(invoke):
        raise TypeError(f"{label} retriever does not expose invoke().")
    results = invoke(query)
    return list(results or [])


def _configured_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _configured_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(0.0, min(value, 5.0))


def hybrid_retrieve(
    query: str,
    dense_retriever,
    bm25_retriever,
    top_n: int = 20,
) -> list[Document]:
    """Run dense and BM25 concurrently, failing open if either one is unavailable.

    The retrievers are read-only for a query; each result set is fused using RRF.
    A failure in one retriever does not disable the other retrieval channel.
    """
    query = str(query or "").strip()
    if not query or top_n <= 0:
        return []

    dense_weight = _configured_float("RAG_DENSE_RRF_WEIGHT", 1.0)
    bm25_weight = _configured_float("RAG_BM25_RRF_WEIGHT", 1.0)
    rank_constant = _configured_int("RAG_RRF_RANK_CONSTANT", 60, 1, 200)

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="rag-retrieval") as pool:
        dense_future = pool.submit(_invoke, dense_retriever, query, "Dense")
        bm25_future = pool.submit(_invoke, bm25_retriever, query, "BM25")
        dense_results: list[Document] = []
        bm25_results: list[Document] = []
        errors: list[str] = []

        try:
            dense_results = dense_future.result()
        except Exception as exc:
            errors.append(f"dense: {exc}")
            LOGGER.warning("Dense retrieval failed; continuing with BM25: %s", exc)

        try:
            bm25_results = bm25_future.result()
        except Exception as exc:
            errors.append(f"bm25: {exc}")
            LOGGER.warning("BM25 retrieval failed; continuing with dense retrieval: %s", exc)

    if not dense_results and not bm25_results and errors:
        raise RuntimeError("Both retrieval channels failed: " + "; ".join(errors))

    merged = reciprocal_rank_fusion(
        dense_results,
        bm25_results,
        k=rank_constant,
        dense_weight=dense_weight,
        bm25_weight=bm25_weight,
    )
    return merged[:max(0, int(top_n))]



def hybrid_retrieve_multi_query(
    queries: list[str] | tuple[str, ...],
    dense_retriever,
    bm25_retriever,
    top_n: int = 20,
) -> list[Document]:
    """Search original and normalized query variants, then fuse their rankings.

    Each variant still uses the existing dense + BM25 + RRF pipeline. A failed
    variant does not discard results from another variant; an empty or single
    variant behaves like the original hybrid_retrieve path.
    """
    if top_n <= 0:
        return []

    variants: list[str] = []
    seen: set[str] = set()
    for raw_query in queries or ():
        query = str(raw_query or "").strip()
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            variants.append(query)
        if len(variants) >= 3:
            break

    if not variants:
        return []
    if len(variants) == 1:
        return hybrid_retrieve(
            variants[0],
            dense_retriever,
            bm25_retriever,
            top_n=top_n,
        )

    rankings: list[list[Document]] = []
    for query in variants:
        try:
            result = hybrid_retrieve(
                query,
                dense_retriever,
                bm25_retriever,
                top_n=top_n,
            )
        except Exception as exc:
            LOGGER.warning(
                "Hybrid retrieval failed for one multilingual query variant; preserving other variants: %s",
                exc,
            )
            continue
        if result:
            rankings.append(result)

    if not rankings:
        return []
    if len(rankings) == 1:
        return rankings[0][:top_n]

    rank_constant = _configured_int("RAG_RRF_RANK_CONSTANT", 60, 1, 200)
    fused = rankings[0]
    for ranking in rankings[1:]:
        fused = reciprocal_rank_fusion(fused, ranking, k=rank_constant)
    return fused[:top_n]
