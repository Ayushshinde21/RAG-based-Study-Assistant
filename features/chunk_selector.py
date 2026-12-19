"""RAG-based selection of the most important lecture chunks.

The selector combines the project's dense vector retrieval, BM25 keyword
retrieval, Reciprocal Rank Fusion (RRF), and CrossEncoder reranking. A small
local lexical score is retained as a fallback and tie-breaker. Selection is
stratified over the full source order so the result covers the lecture from
beginning to end instead of over-selecting one section.
"""

from __future__ import annotations

import copy
import hashlib
import math
import os
import re
import threading
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any

CHUNK_SELECTION_VERSION = "rag-hybrid-multilingual-bm25-weighted-rrf-lazy-crossencoder-topk-v5"
SUMMARY_TOP_K = 50
DETAILED_NOTES_TOP_K = 50

IMPORTANCE_QUERIES = (
    "Core lecture concepts, foundations, definitions, terminology, theories, principles, formulas, equations, laws, algorithms, methods, procedures, worked examples, and step-by-step explanations.",
    "Important applications, use cases, comparisons, advantages, disadvantages, limitations, conclusions, lecturer-emphasized points, and key takeaways from the complete lecture.",
)

# Cache ranking scores, not selected documents: Summary, Detailed Notes and the
# shared lecture evidence map reuse one expensive hybrid retrieval + CrossEncoder
# pass. Both generation features use the same Top-50 evidence set. Content fingerprints invalidate the
# cache automatically when a lecture is reprocessed or its source material changes.
_IMPORTANCE_CACHE: OrderedDict[str, tuple[float, ...]] = OrderedDict()
_IMPORTANCE_CACHE_LOCK = threading.Lock()
_IMPORTANCE_CACHE_INFLIGHT: dict[str, threading.Event] = {}
_IMPORTANCE_CACHE_MAX_ENTRIES = 16

IMPORTANCE_RERANK_QUERY = (
    "How important is this passage for understanding and studying the complete lecture? "
    "Prioritize central concepts, definitions, technical explanations, formulas, algorithms, "
    "procedures, examples, applications, comparisons, limitations, and conclusions."
)

_TOKEN_PATTERN = re.compile(
    r"[a-z][a-z0-9_+#./-]{1,}|[\u0900-\u097f]{2,}",
    flags=re.IGNORECASE,
)
_STOP_WORDS = {
    "about", "above", "after", "again", "against", "also", "among", "and",
    "any", "are", "around", "because", "been", "before", "being", "below",
    "between", "both", "but", "can", "could", "did", "does", "doing", "down",
    "during", "each", "few", "for", "from", "further", "had", "has", "have",
    "having", "here", "how", "into", "its", "just", "more", "most", "not",
    "now", "off", "once", "only", "other", "our", "out", "over", "same",
    "should", "some", "such", "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "those", "through", "under", "until",
    "very", "was", "were", "what", "when", "where", "which", "while", "who",
    "why", "will", "with", "would", "you", "your", "um", "uh", "okay",
    "yeah", "like", "basically", "actually", "right", "so", "just", "going",
    "thing", "things", "let", "lets", "look", "see", "say", "said",
    "और", "है", "हैं", "था", "थे", "थी", "का", "की", "के", "को", "में",
    "से", "पर", "यह", "इस", "एक", "जो", "कि", "तो", "भी", "हम", "आप",
    "कर", "करना", "करते", "करती", "होता", "होती", "होने", "किया", "रहा",
    "रहे", "रही", "अब", "देखो", "समझो", "मतलब", "जैसे",
}
_SIGNAL_PATTERNS = (
    (re.compile(r"(?:\b(?:is defined as|are defined as|definition of|can be defined|refers to|is known as|are known as|is called|are called|means)\b|परिभाषा|परिभाषित|कहलाता|कहलाती|का अर्थ)", re.I), 3.2),
    (re.compile(r"(?:\b(?:important|key concept|key point|crucial|essential|remember|note that|take note|main idea|in particular|most important)\b|महत्वपूर्ण|जरूरी|ज़रूरी|मुख्य|ध्यान दें|याद रखें)", re.I), 2.8),
    (re.compile(r"(?:\b(?:formula|equation|theorem|law|principle|rule|property|characteristic|classification)\b|सूत्र|समीकरण|प्रमेय|सिद्धांत|नियम|गुणधर्म|विशेषता)", re.I), 2.0),
    (re.compile(r"(?:\b(?:algorithm|procedure|process|workflow|method|approach|steps?|stages?|sequence)\b|एल्गोरिदम|कलन विधि|प्रक्रिया|विधि|चरण|क्रम)", re.I), 1.6),
    (re.compile(r"(?:\b(?:advantage|disadvantage|limitation|difference|compared with|in contrast|whereas|however|therefore|thus|hence|because|as a result)\b|लाभ|हानि|अंतर|तुलना|सीमा|इसलिए|क्योंकि)", re.I), 1.3),
    (re.compile(r"(?:=|≤|≥|≠|≈|→|←|∑|∫|√|\bO\s*\(|\\frac|\\sqrt|\\sum)", re.I), 1.8),
    (re.compile(r"(?m)^\s*(?:#{1,6}\s+|[-*•]\s+|\d+[.)]\s+)", re.I), 0.35),
    (re.compile(r"(?:\b(?:e\.g\.|for example|such as|example|case study|worked example)\b|उदाहरण|मिसाल)", re.I), 0.9),
)


def _tokens(text: str) -> list[str]:
    return [
        token.lower().strip("._/-")
        for token in _TOKEN_PATTERN.findall(text or "")
        if len(token.strip("._/-")) >= 2 and token.lower() not in _STOP_WORDS
    ]


def _importance_scores(docs: list[Any]) -> list[float]:
    """Fast local importance signal used for fallback and ranking tie-breaks."""
    tokenized = [_tokens(getattr(doc, "page_content", "") or "") for doc in docs]
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))

    total_docs = max(1, len(docs))
    scores: list[float] = []
    for doc, tokens in zip(docs, tokenized):
        text = getattr(doc, "page_content", "") or ""
        term_counts = Counter(tokens)
        lexical_score = sum(
            min(term_count, 2) * (
                1.0
                + math.log1p(total_docs / (1 + document_frequency[term]))
                + 0.45 * math.log1p(document_frequency[term])
            )
            for term, term_count in term_counts.items()
        )
        lexical_score /= math.sqrt(max(1, len(tokens)))

        signal_score = sum(
            min(3, len(pattern.findall(text))) * weight
            for pattern, weight in _SIGNAL_PATTERNS
        )
        numeric_score = min(2.0, len(re.findall(r"\d+(?:\.\d+)?%?", text)) * 0.12)
        acronym_score = min(1.5, len(re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", text)) * 0.12)
        length_score = min(1.0, len(text) / 450.0)
        short_text_penalty = 1.5 if len(text.strip()) < 100 else 0.0
        scores.append(lexical_score + signal_score + numeric_score + acronym_score + length_score - short_text_penalty)
    return scores


def _document_key(doc: Any) -> tuple:
    metadata = getattr(doc, "metadata", {}) or {}
    return (
        getattr(doc, "page_content", ""),
        metadata.get("source"),
        metadata.get("filename"),
        metadata.get("page_number"),
        metadata.get("slide_number"),
        metadata.get("start_time_str"),
        metadata.get("document_chunk", metadata.get("chunk_id")),
    )


def _ordered_source_documents(docs: list[Any]) -> list[Any]:
    """Restore chunk order within each source if the vector store returns shuffled rows."""
    grouped: dict[tuple[str, str], list[tuple[int, Any, int | None]]] = {}
    group_order: list[tuple[str, str]] = []
    for original_index, doc in enumerate(docs):
        metadata = getattr(doc, "metadata", {}) or {}
        source_type = str(metadata.get("source_type") or "lecture_material").lower()
        source_identity = str(
            metadata.get("document_id")
            or metadata.get("filename")
            or metadata.get("source")
            or "default-source"
        )
        group_key = (source_type, source_identity)
        if group_key not in grouped:
            grouped[group_key] = []
            group_order.append(group_key)
        raw_chunk_order = metadata.get("document_chunk", metadata.get("chunk_id"))
        try:
            chunk_order = int(raw_chunk_order) if raw_chunk_order is not None else None
        except (TypeError, ValueError):
            chunk_order = None
        grouped[group_key].append((original_index, doc, chunk_order))

    source_priority = {"lecture_transcript": 0, "lecturer_material": 1, "uploaded_document": 2}
    group_order.sort(key=lambda key: source_priority.get(key[0], 3))

    ordered: list[Any] = []
    for group_key in group_order:
        members = grouped[group_key]
        members.sort(
            key=lambda item: (
                item[2] is None,
                item[2] if item[2] is not None else item[0],
                item[0],
            )
        )
        ordered.extend(doc for _, doc, _ in members)
    return ordered


def _stratified_ranked_indices(indices: list[int], count: int, scores: list[float]) -> list[int]:
    """Choose one high-scoring chunk in each contiguous region of a source."""
    if count <= 0 or not indices:
        return []
    count = min(count, len(indices))
    selected: list[int] = []
    total = len(indices)
    for slot in range(count):
        start = (slot * total) // count
        end = ((slot + 1) * total) // count
        region = indices[start:end]
        if not region:
            continue
        midpoint = (start + end - 1) / 2
        chosen = max(
            enumerate(region, start=start),
            key=lambda pair: (scores[pair[1]], -abs(pair[0] - midpoint), -pair[1]),
        )[1]
        selected.append(chosen)
    return selected


def _dense_search(retriever: Any, query: str, k: int) -> list[Any]:
    """Query the same vector store at the desired K without mutating chat settings."""
    vector_store = getattr(retriever, "vectorstore", None) or getattr(retriever, "store", None)
    if vector_store is not None and hasattr(vector_store, "similarity_search"):
        return vector_store.similarity_search(query, k=k)

    cloned = copy.copy(retriever)
    search_kwargs = dict(getattr(cloned, "search_kwargs", {}) or {})
    if search_kwargs:
        search_kwargs["k"] = k
        try:
            cloned.search_kwargs = search_kwargs
        except Exception:
            object.__setattr__(cloned, "search_kwargs", search_kwargs)
    elif hasattr(cloned, "k"):
        try:
            cloned.k = k
        except Exception:
            object.__setattr__(cloned, "k", k)
    return list(cloned.invoke(query))


def _bm25_search(retriever: Any, query: str, k: int) -> list[Any]:
    """Run BM25 with an expanded K using a shallow copy to avoid shared-state races."""
    cloned = copy.copy(retriever)
    try:
        cloned.k = k
    except Exception:
        object.__setattr__(cloned, "k", k)
    return list(cloned.invoke(query))


def _percentile_scores(ranked_docs: list[Any]) -> dict[tuple, float]:
    if not ranked_docs:
        return {}
    total = len(ranked_docs)
    return {
        _document_key(doc): 1.0 - (rank / max(1, total - 1))
        for rank, doc in enumerate(ranked_docs)
    }


def _importance_cache_key(docs: list[Any], dense_retriever: Any, bm25_retriever: Any) -> str:
    digest = hashlib.blake2b(digest_size=20)
    digest.update(CHUNK_SELECTION_VERSION.encode("utf-8"))
    digest.update(str(id(getattr(dense_retriever, "vectorstore", None) or getattr(dense_retriever, "store", None))).encode())
    digest.update(str(id(bm25_retriever)).encode())
    for doc in docs:
        content = getattr(doc, "page_content", "") or ""
        metadata = getattr(doc, "metadata", {}) or {}
        digest.update(str(len(content)).encode("ascii"))
        digest.update(content.encode("utf-8", errors="replace"))
        for name in ("source_type", "document_id", "filename", "source", "document_chunk", "chunk_id", "page_number", "slide_number", "start_time_str"):
            digest.update(str(metadata.get(name, "")).encode("utf-8", errors="replace"))
            digest.update(b"\0")
    return digest.hexdigest()


def _rag_importance_scores(
    docs: list[Any],
    target_count: int,
    dense_retriever: Any,
    bm25_retriever: Any,
    local_scores: list[float],
) -> list[float]:
    """Fuse hybrid retrieval and CrossEncoder ranking for both note features."""
    from core.hybrid_retriever import reciprocal_rank_fusion

    # Build one shared candidate pool for Summary, Detailed Notes and the evidence map.
    candidate_k = min(len(docs), max(DETAILED_NOTES_TOP_K * 2, 100))
    rrf_scores: dict[tuple, float] = {}
    retrieved_docs: dict[tuple, Any] = {}

    def search_one(query: str):
        dense_results = _dense_search(dense_retriever, query, candidate_k)
        bm25_results = _bm25_search(bm25_retriever, query, candidate_k)
        try:
            dense_weight = max(0.0, min(5.0, float(os.getenv("RAG_DENSE_RRF_WEIGHT", "1.0"))))
        except (TypeError, ValueError):
            dense_weight = 1.0
        try:
            bm25_weight = max(0.0, min(5.0, float(os.getenv("RAG_BM25_RRF_WEIGHT", "1.0"))))
        except (TypeError, ValueError):
            bm25_weight = 1.0
        try:
            rank_constant = max(1, min(200, int(os.getenv("RAG_RRF_RANK_CONSTANT", "60"))))
        except (TypeError, ValueError):
            rank_constant = 60
        return reciprocal_rank_fusion(
            dense_results,
            bm25_results,
            k=rank_constant,
            dense_weight=dense_weight,
            bm25_weight=bm25_weight,
        )

    with ThreadPoolExecutor(max_workers=min(2, len(IMPORTANCE_QUERIES)), thread_name_prefix="importance-search") as pool:
        query_results = list(pool.map(search_one, IMPORTANCE_QUERIES))

    for fused in query_results:
        for rank, doc in enumerate(fused[:candidate_k]):
            key = _document_key(doc)
            rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (60 + rank + 1)
            retrieved_docs[key] = doc

    if not retrieved_docs:
        return local_scores

    rrf_ranked = sorted(rrf_scores, key=rrf_scores.get, reverse=True)
    candidate_limit = min(len(rrf_ranked), candidate_k)
    candidates = [retrieved_docs[key] for key in rrf_ranked[:candidate_limit]]
    rrf_percentiles = _percentile_scores(candidates)

    cross_percentiles: dict[tuple, float] = {}
    try:
        from core.reranker import rerank_with_scores
        cross_scored = rerank_with_scores(
            IMPORTANCE_RERANK_QUERY,
            candidates,
            top_n=len(candidates),
        )
        # A fail-open reranker returns (None, doc) pairs in RRF order. Do not
        # mistake that fallback order for an actual CrossEncoder relevance score.
        cross_ranked = [doc for score, doc in cross_scored if score is not None]
        if cross_ranked:
            cross_percentiles = _percentile_scores(cross_ranked)
    except Exception as exc:
        print(f"Importance CrossEncoder unavailable; using hybrid RRF ranking: {exc}")

    local_ranked = [docs[index] for index in sorted(range(len(docs)), key=lambda index: local_scores[index], reverse=True)]
    local_percentiles = _percentile_scores(local_ranked)

    final_scores: list[float] = []
    for doc in docs:
        key = _document_key(doc)
        local_score = local_percentiles.get(key, 0.0)
        rrf_score = rrf_percentiles.get(key, 0.0)
        cross_score = cross_percentiles.get(key, 0.0)
        if cross_percentiles:
            final_scores.append(0.20 * local_score + 0.40 * rrf_score + 0.40 * cross_score)
        else:
            # Renormalize the available signals when CrossEncoder is disabled or unavailable.
            final_scores.append((0.20 * local_score + 0.40 * rrf_score) / 0.60)

    print(
        f"Importance retrieval: {len(IMPORTANCE_QUERIES)} parallel dense/BM25 queries; "
        f"RRF candidates={len(retrieved_docs)}, CrossEncoder reranked={len(candidates)}"
    )
    return final_scores


def _get_importance_scores(
    docs: list[Any],
    dense_retriever: Any,
    bm25_retriever: Any,
) -> list[float]:
    if dense_retriever is None or bm25_retriever is None:
        return _importance_scores(docs)

    cache_key = _importance_cache_key(docs, dense_retriever, bm25_retriever)
    with _IMPORTANCE_CACHE_LOCK:
        cached = _IMPORTANCE_CACHE.get(cache_key)
        if cached is not None:
            _IMPORTANCE_CACHE.move_to_end(cache_key)
            print("Importance retrieval: reused cached lecture ranking")
            return list(cached)
        event = _IMPORTANCE_CACHE_INFLIGHT.get(cache_key)
        is_owner = event is None
        if is_owner:
            event = threading.Event()
            _IMPORTANCE_CACHE_INFLIGHT[cache_key] = event

    if not is_owner:
        # If Summary and Detailed Notes are requested together, wait briefly for
        # the first retrieval pass instead of doing the same heavy work twice.
        if event.wait(timeout=20):
            with _IMPORTANCE_CACHE_LOCK:
                cached = _IMPORTANCE_CACHE.get(cache_key)
                if cached is not None:
                    _IMPORTANCE_CACHE.move_to_end(cache_key)
                    print("Importance retrieval: reused concurrently computed lecture ranking")
                    return list(cached)
        print("Importance retrieval: concurrent ranking did not finish in time; using local fallback")
        return _importance_scores(docs)

    try:
        local_scores = _importance_scores(docs)
        try:
            scores = _rag_importance_scores(
                docs,
                max(SUMMARY_TOP_K, DETAILED_NOTES_TOP_K),
                dense_retriever,
                bm25_retriever,
                local_scores,
            )
        except Exception as exc:
            print(f"Importance hybrid retrieval failed; using local importance fallback: {exc}")
            scores = local_scores

        with _IMPORTANCE_CACHE_LOCK:
            _IMPORTANCE_CACHE[cache_key] = tuple(scores)
            _IMPORTANCE_CACHE.move_to_end(cache_key)
            while len(_IMPORTANCE_CACHE) > _IMPORTANCE_CACHE_MAX_ENTRIES:
                _IMPORTANCE_CACHE.popitem(last=False)
        return scores
    finally:
        with _IMPORTANCE_CACHE_LOCK:
            inflight_event = _IMPORTANCE_CACHE_INFLIGHT.pop(cache_key, None)
            if inflight_event is not None:
                inflight_event.set()


def select_important_chunks(
    docs: list[Any],
    *,
    top_k: int,
    dense_retriever: Any = None,
    bm25_retriever: Any = None,
) -> list[Any]:
    """Return up to ``top_k`` important chunks spread across the full lecture."""
    if not docs:
        return []
    docs = _ordered_source_documents(docs)
    target_count = min(len(docs), max(1, int(top_k)))
    if len(docs) <= target_count:
        return docs

    scores = _get_importance_scores(docs, dense_retriever, bm25_retriever)

    lecturer_indices = [
        index for index, doc in enumerate(docs)
        if str((getattr(doc, "metadata", {}) or {}).get("source_type", "")).lower() == "lecturer_material"
    ]
    lecturer_index_set = set(lecturer_indices)
    transcript_indices = [index for index in range(len(docs)) if index not in lecturer_index_set]

    if not lecturer_indices or not transcript_indices or target_count == 1:
        chosen = _stratified_ranked_indices(list(range(len(docs))), target_count, scores)
    else:
        lecturer_count = min(len(lecturer_indices), max(1, round(target_count / 3)))
        transcript_count = min(len(transcript_indices), target_count - lecturer_count)
        while lecturer_count + transcript_count < target_count:
            if transcript_count < len(transcript_indices):
                transcript_count += 1
            elif lecturer_count < len(lecturer_indices):
                lecturer_count += 1
            else:
                break
        chosen = (
            _stratified_ranked_indices(transcript_indices, transcript_count, scores)
            + _stratified_ranked_indices(lecturer_indices, lecturer_count, scores)
        )

    selected_set = set(chosen)
    selected = [doc for index, doc in enumerate(docs) if index in selected_set]
    print(f"Selected {len(selected)}/{len(docs)} important lecture chunks (target={target_count})")
    return selected


def select_summary_chunks(
    docs: list[Any],
    *,
    dense_retriever: Any = None,
    bm25_retriever: Any = None,
) -> list[Any]:
    return select_important_chunks(
        docs,
        top_k=SUMMARY_TOP_K,
        dense_retriever=dense_retriever,
        bm25_retriever=bm25_retriever,
    )


def select_detailed_notes_chunks(
    docs: list[Any],
    *,
    dense_retriever: Any = None,
    bm25_retriever: Any = None,
) -> list[Any]:
    return select_important_chunks(
        docs,
        top_k=DETAILED_NOTES_TOP_K,
        dense_retriever=dense_retriever,
        bm25_retriever=bm25_retriever,
    )
