from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_dataset(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("Evaluation dataset is empty.")
    if path.suffix.lower() == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        rows = json.loads(text)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Dataset must be a non-empty JSON array or JSONL file.")
    for row in rows:
        required = {"question_id", "lecture_id", "language", "query", "answerable", "relevant_chunk_ids"}
        missing = required - set(row)
        if missing:
            raise ValueError(f"Question {row.get('question_id', '<unknown>')} is missing: {sorted(missing)}")
        if row["language"] not in {"english", "hindi", "hinglish"}:
            raise ValueError(f"Unsupported language for question {row['question_id']}: {row['language']}")
        if not row["answerable"] and row["relevant_chunk_ids"]:
            raise ValueError(f"Unanswerable question {row['question_id']} must have no relevant_chunk_ids.")
        if row["answerable"] and not row["relevant_chunk_ids"]:
            raise ValueError(f"Answerable question {row['question_id']} needs relevant_chunk_ids.")
    return rows


def chunk_identifiers(doc) -> set[str]:
    metadata = doc.metadata or {}
    source = metadata.get("filename") or metadata.get("source")
    chunk_id = metadata.get("document_chunk", metadata.get("chunk_id"))
    identifiers = set()
    if source and chunk_id is not None:
        identifiers.add(f"{source}::{chunk_id}")
    if chunk_id is not None:
        identifiers.add(str(chunk_id))
    explicit = metadata.get("evaluation_id")
    if explicit:
        identifiers.add(str(explicit))
    return identifiers


def _recall_at(retrieved: list[set[str]], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    found = set().union(*retrieved[:k]) if retrieved[:k] else set()
    return len(found & relevant) / len(relevant)


def _reciprocal_rank(retrieved: list[set[str]], relevant: set[str], k: int) -> float:
    for rank, identifiers in enumerate(retrieved[:k], start=1):
        if identifiers & relevant:
            return 1.0 / rank
    return 0.0


def evaluate(rows: list[dict], hybrid_k: int, rerank_k: int) -> dict:
    from core.bm25_index import build_bm25_retriever
    from core.hybrid_retriever import hybrid_retrieve
    from core.query_rewriter import rewrite_follow_up_query
    from core.reranker import rerank
    from core.vector_store import (
        embedding_model_for_documents,
        get_all_docs_from_store,
        get_dense_retriever,
        get_lecture,
        load_vector_store,
    )

    lecture_cache = {}
    results = []
    for row in rows:
        lecture_id = str(row["lecture_id"])
        if lecture_id not in lecture_cache:
            lecture = get_lecture(lecture_id)
            if not lecture:
                raise ValueError(f"Lecture not found: {lecture_id}")
            owner_user_id = lecture.get("owner_user_id")
            store = load_vector_store(
                lecture["collection_name"],
                owner_user_id=owner_user_id,
                inspection_only=True,
            )
            docs = get_all_docs_from_store(store)
            if not docs:
                raise ValueError(f"Lecture index is empty: {lecture_id}")
            model_name = embedding_model_for_documents(docs)
            store = load_vector_store(
                lecture["collection_name"],
                owner_user_id=owner_user_id,
                embedding_model=model_name,
            )
            lecture_cache[lecture_id] = (
                get_dense_retriever(store, k=hybrid_k),
                build_bm25_retriever(docs, k=hybrid_k),
            )

        dense, bm25 = lecture_cache[lecture_id]
        history = [
            SimpleNamespace(
                type="human" if item["role"] == "student" else "ai",
                content=item["content"],
            )
            for item in row.get("history", [])
        ]
        retrieval_query = rewrite_follow_up_query(row["query"], history)
        hybrid_docs = hybrid_retrieve(retrieval_query, dense, bm25, top_n=hybrid_k)
        # Collect full candidate scores for threshold calibration independently
        # of the currently configured production cutoff.
        ranked_candidates = rerank(
            retrieval_query, hybrid_docs, top_n=hybrid_k, min_score=float("-inf")
        )
        final_docs = ranked_candidates[:rerank_k]
        final_ids = [chunk_identifiers(doc) for doc in final_docs]
        relevant = {str(item) for item in row["relevant_chunk_ids"]}
        answerable = bool(row["answerable"])
        scored_candidates = [
            (chunk_identifiers(doc), float((doc.metadata or {}).get("reranker_score", 0.0)))
            for doc in ranked_candidates
        ]
        best_relevant_score = max(
            (score for identifiers, score in scored_candidates if identifiers & relevant),
            default=None,
        ) if answerable else None
        top_score = max((score for _, score in scored_candidates), default=None)
        results.append({
            "question_id": row["question_id"],
            "language": row["language"],
            "answerable": answerable,
            "recall_at_3": _recall_at(final_ids, relevant, 3) if answerable else None,
            "recall_at_5": _recall_at(final_ids, relevant, 5) if answerable else None,
            "mrr_at_5": _reciprocal_rank(final_ids, relevant, 5) if answerable else None,
            "unanswerable_retrieved": bool(final_docs) if not answerable else None,
            "top_reranker_score": top_score,
            "best_relevant_score": best_relevant_score,
            "scored_candidates": [score for _, score in scored_candidates],
            "has_relevant_candidate": bool(best_relevant_score is not None) if answerable else None,
            "hybrid_candidate_count": len(hybrid_docs),
        })
    return summarize(results)


def summarize(results: list[dict]) -> dict:
    report = {}
    threshold_raw = os.getenv("RERANKER_MIN_SCORE", "").strip()
    active_threshold = float(threshold_raw) if threshold_raw else None
    languages = sorted({row["language"] for row in results})
    for language in ["overall", *languages]:
        selected = results if language == "overall" else [r for r in results if r["language"] == language]
        answerable = [r for r in selected if r["answerable"]]
        unanswerable = [r for r in selected if not r["answerable"]]
        average = lambda key: round(sum(r[key] for r in answerable) / len(answerable), 4) if answerable else None
        threshold_sweep = []
        for threshold in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            answerable_detected = sum(
                1 for row in answerable
                if row["best_relevant_score"] is not None and row["best_relevant_score"] >= threshold
            )
            unanswerable_accepted = sum(
                1 for row in unanswerable
                if row["top_reranker_score"] is not None and row["top_reranker_score"] >= threshold
            )
            threshold_sweep.append({
                "threshold": threshold,
                "answerable_recall": round(answerable_detected / len(answerable), 4) if answerable else None,
                "unanswerable_false_positive_rate": round(unanswerable_accepted / len(unanswerable), 4) if unanswerable else None,
            })
        report[language] = {
            "questions": len(selected),
            "answerable_questions": len(answerable),
            "unanswerable_questions": len(unanswerable),
            "recall_at_3": average("recall_at_3"),
            "recall_at_5": average("recall_at_5"),
            "mrr_at_5": average("mrr_at_5"),
            "active_reranker_threshold": active_threshold,
            "unanswerable_false_positive_rate_at_active_threshold": (
                round(
                    sum(
                        1 for row in unanswerable
                        if row["top_reranker_score"] is not None
                        and row["top_reranker_score"] >= active_threshold
                    ) / len(unanswerable),
                    4,
                )
                if unanswerable and active_threshold is not None else None
            ),
            "threshold_calibration": threshold_sweep,
        }
    return report


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Evaluate Campus Study Desk hybrid retrieval and reranking.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--hybrid-k", type=int, default=10)
    parser.add_argument("--rerank-k", type=int, default=5)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if args.hybrid_k < 1 or args.rerank_k < 1 or args.rerank_k > args.hybrid_k:
        parser.error("Require hybrid-k >= rerank-k >= 1.")

    rows = load_dataset(args.dataset)
    report = evaluate(rows, args.hybrid_k, args.rerank_k)
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
