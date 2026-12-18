# Retrieval evaluation dataset

Use this dataset to compare the current baseline against multilingual embeddings,
query contextualization, reranking and chunking changes. Do not tune a reranker
threshold on the same small set used for the final reported result.

## Dataset target

Build 50–100 reviewed questions across at least 3–5 different lectures:

- 35% English questions
- 25% Hindi questions (Devanagari)
- 25% Hinglish questions (Latin script)
- 15% unanswerable questions, distributed across languages

Include definition, explanation, comparison, procedural, detail-location,
follow-up-reference and unanswerable questions. Include a few long and short
lectures. For answerable examples, label one or more relevant chunk identifiers
using the exact identifier format below. Have a second reviewer verify a sample
of the labels before using the results in a paper or competition report.

## Format

The dataset is a JSON array matching `dataset.schema.json`. Each row contains:

- `question_id`: stable unique ID.
- `lecture_id`: existing lecture ID from the Campus Study Desk library.
- `language`: `english`, `hindi` or `hinglish`.
- `query`: the student's original question.
- `answerable`: false for questions whose answer is absent from that lecture.
- `relevant_chunk_ids`: an empty array for unanswerable rows; otherwise use
  `FILENAME::CHUNK_ID` (preferred), `chunk_id` or `document_chunk` values.
- `history`: optional prior turns for follow-up-query evaluation. Roles are
  `student` and `assistant`.

The evaluator identifies a chunk as `FILENAME::CHUNK_ID` when filename/source
and chunk metadata are present. It also accepts the raw `chunk_id` or
`document_chunk` value. Keep labels unique within a lecture where possible.

## Run

From the project root, after setting the same database/vector-store environment
as the application:

```bash
python scripts/evaluate_retrieval.py --dataset evaluation/retrieval_dataset.json --hybrid-k 10 --rerank-k 5
```

The runner reports Recall@3, Recall@5 and MRR@5 for answerable questions,
per-language breakdowns, and a threshold sweep showing answerable recall against
unanswerable false-positive rate. When `RERANKER_MIN_SCORE` is configured, it
also reports the false-positive rate at that active cutoff. Save the output
alongside the commit and model configuration for each experiment.

The dataset file itself is intentionally not pre-filled with invented labels.
Create `retrieval_dataset.json` by reviewing actual chunks in your lectures.
