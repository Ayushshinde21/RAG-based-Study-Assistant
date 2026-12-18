# Phase 1 — RAG quality improvements

This phase improves retrieval without replacing the existing application workflow.
The existing FastAPI routes, hybrid Dense + BM25 retrieval, RRF fusion, source
metadata, chat persistence, Summary, Detailed Notes, Quiz and Faculty/Classroom
features are retained.

## Implemented in this revision

1. **Multilingual embedding configuration**
   - New indexes use `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
     by default (384 dimensions, so the current pgvector dimension remains 384).
   - E5-small is supported with the required `query:` and `passage:` prefixes
     when selected through `EMBEDDING_MODEL`.
   - New chunks store `embedding_model` and `embedding_dimensions` metadata.
   - Existing indexes without model metadata are treated as legacy
     `all-MiniLM-L6-v2` indexes. The runtime selects the model that matches each
     lecture instead of silently querying old vectors with a new model.
   - `scripts/reindex_embeddings.py` safely migrates old lectures: it builds and
     verifies a new collection, switches the stable lecture ID to that
     collection, and only then removes the old collection.
   - The Docker image preloads both embedding models for offline runtime.

2. **Follow-up query contextualization**
   - Before hybrid retrieval, the latest student question and assistant answer
     are added to referential follow-ups such as “explain the second one again”,
     “what about its disadvantages?”, “isko dobara samjhao” and Hindi equivalents.
   - This is a bounded, rule-based step and makes no additional LLM call.
   - The original question is still sent to the answer prompt and stored in chat
     history. Standalone questions pass through unchanged.

3. **Multilingual reranker and lazy loading**
   - `BAAI/bge-reranker-v2-m3` is the default configured reranker. It is loaded
     only when retrieval first needs it (or explicitly during warmup).
   - `RERANKER_MODEL` can select another CrossEncoder-compatible model.
   - `RERANKER_MIN_SCORE` is optional. It is deliberately blank by default until
     a project-specific threshold has been calibrated using the provided
     multilingual/unanswerable evaluation dataset.
   - When a configured threshold removes all candidates, Chat returns the
     lecture-grounded fallback without calling the generation LLM.

4. **Fixed chunking configuration**
   - Fixed-size chunking now defaults to 900 characters with 120 characters of
     overlap, configurable through `FIXED_CHUNK_SIZE` and
     `FIXED_CHUNK_OVERLAP`.
   - The chosen chunk configuration is stored in chunk metadata.
   - The default semantic transcript chunking path is not replaced. Parent-child
     retrieval remains a benchmark-driven follow-up, not an untested rewrite.

5. **Evaluation support**
   - `evaluation/dataset.schema.json` defines a multilingual benchmark dataset.
   - `evaluation/README.md` describes a 50–100 question target with English,
     Hindi, Hinglish and unanswerable questions.
   - `scripts/evaluate_retrieval.py` measures Recall@3, Recall@5, MRR@5,
     unanswerable retrieval false-positive rate, per-language breakdowns and a
     reranker threshold sweep.
   - `features/evaluator.py` now obtains embeddings from the configured project
     embedding client instead of hardcoding an English-only model.

## Configuration

Copy the retrieval settings from `.env.example` into the active `.env` or
Cloud Run environment. Keep `VECTOR_DIMENSIONS=384` for the selected default
model. If selecting a different model, verify its output dimensions and database
schema before indexing.

```dotenv
VECTOR_DIMENSIONS=384
EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
LEGACY_EMBEDDING_MODEL=all-MiniLM-L6-v2
EMBEDDING_DEVICE=cpu
RERANKER_MODEL=BAAI/bge-reranker-v2-m3
RERANKER_DEVICE=cpu
RERANKER_MAX_LENGTH=512
RERANKER_MIN_SCORE=
FIXED_CHUNK_SIZE=900
FIXED_CHUNK_OVERLAP=120
```

## Rollout notes

- Back up the database and vector store before migrating. Existing untagged vector indexes remain paired with `all-MiniLM-L6-v2`.
  Newly uploaded/re-indexed lectures use the configured multilingual model.
  This avoids a silent vector-space mismatch. Existing lectures can be migrated
  after a backup: stop the API, run the dry-run command, review the list, then run
  the migration command and restart the API. For one lecture, replace `--all`
  with `--lecture-id <ID>`.

```bash
python scripts/reindex_embeddings.py --all --dry-run
python scripts/reindex_embeddings.py --all
```
  The script preserves the lecture ID and its classroom/history references.
- Do not change `VECTOR_DIMENSIONS` on an existing PostgreSQL deployment without
  a planned pgvector schema/index migration. BGE-M3 embeddings are 1,024
  dimensional and are not the drop-in default in this phase.
- The reranker threshold must remain blank until the evaluation dataset is
  populated and reviewed. Choose a threshold on a development split, then
  report final metrics on a separate held-out split.
- The 900/120 fixed-chunk setting applies to new fixed-chunk operations only.
  It does not rewrite previously indexed lecture chunks. Semantic transcript
  chunking remains as before.
- The retrieval benchmark has a schema and runner, but no synthetic ground-truth
  labels are shipped. Populate labels from real lecture chunks before reporting
  performance claims.

## Validation

Run focused tests and the full project suite after installing
`requirements.txt`:

```bash
python -m pytest -q tests/test_query_rewriter.py tests/test_reranker.py tests/test_embedding_model_compatibility.py tests/test_rag_retrieval_flow.py tests/test_chunker.py
python -m pytest -q
```

Run the retrieval benchmark after building and reviewing the dataset:

```bash
python scripts/evaluate_retrieval.py --dataset evaluation/retrieval_dataset.json --hybrid-k 10 --rerank-k 5 --output evaluation/results/phase1.json
```

Compare the report against a saved baseline using the same question set, same
lecture versions and same relevant-chunk labels.
