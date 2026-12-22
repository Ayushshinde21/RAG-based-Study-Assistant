#!/usr/bin/env python3
"""Measure how well chat retrieval finds the passages that answer a question.

For every question in eval/questions.json the script runs the same retrieval steps the
chat uses and checks whether a retrieved chunk contains the evidence phrase that answers
the question. It reports hit@1, hit@3, hit@k and MRR, lists the misses, and, when the
reranker is used, shows how rerank scores differ between answerable and unanswerable
questions so CHAT_LOW_CONFIDENCE_SCORE can be set from data.

Examples
  python scripts/eval_retrieval.py --bm25-only        fast; keyword search only, no model downloads
  python scripts/eval_retrieval.py                    full chat retrieval (embeddings + reranker)
  python scripts/eval_retrieval.py --json run1.json   also save per-question results

To compare two settings, run twice with the environment changed, for example
  CLEAN_TRANSCRIPTS=0 python scripts/eval_retrieval.py
  CLEAN_TRANSCRIPTS=1 python scripts/eval_retrieval.py

The script indexes into a temporary folder and never touches your real chroma_db.
"""
import argparse
import json
import os
import re
import statistics
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TIMESTAMP = re.compile(r"\[\d{1,3}(?::\d{2}){1,2}\]")
_WORD = re.compile(r"[\w\u0900-\u097f]+")


def norm(text: str) -> str:
    """Lowercase words only: case, punctuation and timestamps are ignored when matching."""
    return " ".join(_WORD.findall(_TIMESTAMP.sub(" ", text or "").lower()))


def contains_evidence(chunk_text: str, evidence: list[str]) -> bool:
    haystack = f" {norm(chunk_text)} "
    return any(norm(phrase) and f" {norm(phrase)} " in haystack for phrase in evidence)


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * pct / 100
    low, high = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", default=str(ROOT / "eval" / "questions.json"))
    parser.add_argument("--k", type=int, default=6, help="chunks kept for the answer, like CHAT_CONTEXT_CHUNKS (default 6)")
    parser.add_argument("--pool", type=int, default=int(os.getenv("CHAT_RETRIEVAL_POOL", "24")),
                        help="candidates fetched per retriever before reranking (default 24)")
    parser.add_argument("--bm25-only", action="store_true", help="keyword search only; needs no embedding or reranker model")
    parser.add_argument("--old-bm25-tokenizer", action="store_true",
                        help="use LangChain's default whitespace tokenizer instead of core.bm25_index.tokenize")
    parser.add_argument("--chunking", choices=["fixed", "semantic"],
                        help="default: fixed with --bm25-only, otherwise semantic like the app")
    parser.add_argument("--lecture", action="append", help="only evaluate this lecture id (repeatable)")
    parser.add_argument("--json", help="write per-question results to this file")
    parser.add_argument("--verbose", action="store_true", help="print every question, not only the misses")
    return parser.parse_args()


def load_chunks(path: Path, method: str):
    from core.chunker import chunk_from_file, chunk_text, load_transcript
    if method == "semantic":
        return chunk_from_file(str(path), method="semantic")
    return chunk_text(load_transcript(str(path)), source=path.name, method="fixed")


def make_retriever(docs, lecture_id: str, args):
    """Return retrieve(question, k) -> (docs, scores or None) that mirrors the chat."""
    from langchain_community.retrievers import BM25Retriever
    if args.old_bm25_tokenizer:
        bm25 = BM25Retriever.from_documents(docs)
        bm25.k = args.pool
    else:
        from core.bm25_index import build_bm25_retriever
        bm25 = build_bm25_retriever(docs, k=args.pool)

    if args.bm25_only:
        return lambda question, k: (bm25.invoke(question)[:k], None)

    from core.hybrid_retriever import hybrid_retrieve
    from core.rag_engine import _rank_documents, _with_k
    from core.vector_store import build_vector_store, get_dense_retriever

    store = build_vector_store(docs, reset=True, collection_name=f"eval_{lecture_id}")
    dense = _with_k(get_dense_retriever(store, k=10), args.pool)
    wide_bm25 = _with_k(bm25, args.pool)

    def retrieve(question: str, k: int):
        retrieved = hybrid_retrieve(question, dense, wide_bm25, top_n=args.pool)
        return _rank_documents(question, retrieved, k)

    return retrieve


def summarize(results: list[dict], k: int) -> dict:
    count = len(results)
    if not count:
        return {"questions": 0}
    ranks = [r["rank"] for r in results]
    return {
        "questions": count,
        "hit@1": sum(1 for rank in ranks if rank == 1) / count,
        "hit@3": sum(1 for rank in ranks if rank is not None and rank <= 3) / count,
        f"hit@{k}": sum(1 for rank in ranks if rank is not None and rank <= k) / count,
        f"mrr@{k}": sum(1 / rank for rank in ranks if rank is not None and rank <= k) / count,
    }


def print_metrics(title: str, metrics: dict) -> None:
    if not metrics.get("questions"):
        print(f"  {title:<22} no answerable questions")
        return
    values = "  ".join(f"{name} {value:.2f}" for name, value in metrics.items() if name != "questions")
    print(f"  {title:<22} n={metrics['questions']:<3} {values}")


def main() -> None:
    args = parse_args()
    chunking = args.chunking or ("fixed" if args.bm25_only else "semantic")

    # Keep the evaluation away from the real index: it builds into a throwaway folder.
    scratch = tempfile.mkdtemp(prefix="eval_chroma_")
    os.environ["CHROMA_DIR"] = scratch
    os.environ["VECTOR_STORE_BACKEND"] = "chroma"
    os.environ["CHROMA_MODE"] = "local"

    spec = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    questions = [q for q in spec["questions"] if not args.lecture or q["lecture"] in args.lecture]
    if not questions:
        sys.exit("No questions to evaluate.")

    retrievers, lecture_docs = {}, {}
    for lecture_id in sorted({q["lecture"] for q in questions}):
        path = Path(spec["lectures"][lecture_id])
        path = path if path.is_absolute() else ROOT / path
        print(f"Indexing '{lecture_id}' ({chunking} chunking)...", flush=True)
        lecture_docs[lecture_id] = load_chunks(path, chunking)
        retrievers[lecture_id] = make_retriever(lecture_docs[lecture_id], lecture_id, args)

    results, invalid = [], []
    for item in questions:
        docs = lecture_docs[item["lecture"]]
        retrieved, scores = retrievers[item["lecture"]](item["question"], args.k)
        best_score = scores[0] if scores else None
        if item.get("out_of_scope"):
            results.append({"id": item["id"], "kind": "out_of_scope", "lecture": item["lecture"], "answerable": False,
                            "rank": None, "best_score": best_score, "question": item["question"]})
            continue
        evidence = item["evidence"]
        if not any(contains_evidence(doc.page_content, evidence) for doc in docs):
            invalid.append(item)   # the answer is split across chunks or the set is out of date
            continue
        rank = next((i for i, doc in enumerate(retrieved, 1) if contains_evidence(doc.page_content, evidence)), None)
        results.append({"id": item["id"], "kind": item["kind"], "lecture": item["lecture"], "answerable": True,
                        "rank": rank, "best_score": best_score, "question": item["question"],
                        "top_chunk": (retrieved[0].page_content[:110].replace("\n", " ") if retrieved else "")})

    answerable = [r for r in results if r["answerable"]]
    mode = "BM25 only" if args.bm25_only else "hybrid + rerank"
    tokenizer = "LangChain default" if args.old_bm25_tokenizer else "core.bm25_index"
    print(f"\n=== Retrieval evaluation ({mode}; chunking={chunking}; k={args.k}; pool={args.pool}; "
          f"BM25 tokenizer={tokenizer}; CLEAN_TRANSCRIPTS={os.getenv('CLEAN_TRANSCRIPTS', '1')}) ===")
    print(f"chunks: " + ", ".join(f"{name}={len(docs)}" for name, docs in lecture_docs.items()))
    overall = summarize(answerable, args.k)
    print_metrics("ALL", overall)
    print("by lecture")
    for lecture_id in lecture_docs:
        print_metrics(lecture_id, summarize([r for r in answerable if r["lecture"] == lecture_id], args.k))
    print("by question kind")
    kinds = defaultdict(list)
    for r in answerable:
        kinds[r["kind"]].append(r)
    for kind, rows in sorted(kinds.items()):
        print_metrics(kind, summarize(rows, args.k))

    if invalid:
        print(f"\n{len(invalid)} question(s) skipped: no single chunk contains the evidence "
              f"(split across a chunk boundary, or the transcript changed): " + ", ".join(i["id"] for i in invalid))

    misses = [r for r in answerable if r["rank"] is None]
    shown = answerable if args.verbose else misses
    if shown:
        print(f"\n{'All questions' if args.verbose else 'Misses (answer not in the top ' + str(args.k) + ')'}:")
        for r in shown:
            where = f"rank {r['rank']}" if r["rank"] else "MISS"
            print(f"  [{where:>7}] {r['id']:<9} {r['question']}")
            if not r["rank"]:
                print(f"            top chunk was: {r['top_chunk']}")

    in_scores = [r["best_score"] for r in answerable if r["best_score"] is not None]
    out_scores = [r["best_score"] for r in results if not r["answerable"] and r["best_score"] is not None]
    if in_scores and out_scores:
        low_in = percentile(in_scores, 10)
        high_out = max(out_scores)
        print("\nRerank score of the best chunk (use this to set CHAT_LOW_CONFIDENCE_SCORE):")
        print(f"  answerable questions   : min {min(in_scores):.2f}  10th percentile {low_in:.2f}  median {statistics.median(in_scores):.2f}")
        print(f"  unanswerable questions : median {statistics.median(out_scores):.2f}  max {high_out:.2f}")
        if high_out < low_in:
            print(f"  -> clean separation. CHAT_LOW_CONFIDENCE_SCORE={(high_out + low_in) / 2:.2f} would flag unanswerable questions "
                  f"without flagging 90% of answerable ones.")
        else:
            print("  -> the ranges overlap; keep the default and treat the low-confidence note as a soft hint only.")

    if args.json:
        Path(args.json).write_text(json.dumps({
            "config": {"mode": mode, "chunking": chunking, "k": args.k, "pool": args.pool, "bm25_tokenizer": tokenizer,
                       "clean_transcripts": os.getenv("CLEAN_TRANSCRIPTS", "1")},
            "metrics": overall, "results": results, "skipped": [i["id"] for i in invalid],
        }, indent=2), encoding="utf-8")
        print(f"\nSaved {args.json}")


if __name__ == "__main__":
    main()