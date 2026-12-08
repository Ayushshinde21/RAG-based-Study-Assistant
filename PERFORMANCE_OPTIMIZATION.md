# RAG Study Assistant performance configuration

## Runtime defaults

- Summary: up to 50 RAG-importance-ranked chunks.
- Detailed Notes: up to 50 RAG-importance-ranked chunks.
- Quiz: unchanged; its existing maximum 15 representative chunks and token-budget fallback are preserved.
- Chat: dense and BM25 retrieval run concurrently, then the existing CrossEncoder reranker chooses the final context.
- Model routing: Summary, Detailed Notes and the shared evidence map use Gemini Flash when `GEMINI_API_KEY` is configured and `AI_PROVIDER=auto`; otherwise they use Groq. Chat and Quiz remain on Groq.
- Generation batches: start at 14,000 characters; complete prompts are still checked against the configured TPM budget before dispatch. Oversized batches are split safely.
- Groq concurrency: up to two in-flight requests by default, constrained by the shared TPM, RPM, TPD and RPD budgets.
- Importance ranking: two broad dense/BM25 searches, RRF and CrossEncoder reranking. The resulting scores are cached by lecture content and shared between Summary and Detailed Notes.

## `.env` values to check

```env
GROQ_SUMMARY_MODEL=openai/gpt-oss-20b
GROQ_DETAILED_NOTES_MODEL=openai/gpt-oss-20b
GROQ_QUIZ_MODEL=openai/gpt-oss-20b
GROQ_CHAT_MODEL=openai/gpt-oss-20b
GROQ_SUMMARY_REASONING_EFFORT=low
GROQ_DETAILED_NOTES_REASONING_EFFORT=low
GROQ_CHAT_REASONING_EFFORT=low
DETAILED_NOTES_BATCH_CHARS=14000
GENERATION_MAP_CONCURRENCY=2
GROQ_MAX_INFLIGHT_REQUESTS=2
GROQ_TPM_BUDGET=6000
GROQ_PROMPT_TOKEN_SAFETY_MARGIN=250
GEMINI_TPM_BUDGET=120000
GEMINI_PROMPT_TOKEN_SAFETY_MARGIN=250
GEMINI_MAP_MAX_INPUT_CHARS=200000
GEMINI_THINKING_LEVEL=low
```

To apply the settings safely to an existing Windows `.env`, run `powershell -ExecutionPolicy Bypass -File .\scripts\apply_performance_config.ps1`. The script first backs up `.env`, updates only performance-related entries, and preserves API keys, database settings, quota limits, and Quiz configuration. Keep TPM/RPM/TPD/RPD below the provider limits displayed for your Groq account. Do not raise quota settings just to make the queue appear faster.

## Timing and acceptance targets

The application writes `[PERF] Summary` and `[PERF] Detailed Notes` timing lines with retrieval, batching, generation/merge and total durations. Validate these on the deployment with representative short and long videos. Desired targets of approximately 1–1.5 minutes for Summary and 3 minutes for Detailed Notes are operational goals, not guarantees: Groq queueing, account quotas, model latency, source length and output length remain external constraints.

## Safety and preserved behavior

- No change to transcription, semantic chunking, ChromaDB, BM25 indexing, RRF scoring semantics, CrossEncoder relevance ranking, source citations, authentication or user data isolation.
- Quiz generation logic is unchanged.
- The distributed limiter still admits requests FIFO and reserves estimated input plus output tokens before dispatch. The two-slot setting does not bypass token or request-rate limits.
- Generation checkpoints include model, prompt, batch size and ranking-policy fingerprints so results from old configurations are not reused accidentally.


## Shared Gemini generation path

- `AI_PROVIDER=auto` sends Summary, Detailed Notes, and the shared evidence map to `gemini-3.8-flash` when `GEMINI_API_KEY` and the `google-genai` SDK are available. Otherwise the existing Groq fallback remains available. Chat and Quiz continue using Groq.
- One hybrid importance retrieval ranking is cached per lecture. Summary and Detailed Notes now both use the top 50 chunks selected across the lecture, with Dense + BM25 + RRF + CrossEncoder ranking retained.
- One source-labelled lecture evidence map is cached and reused by the two generation features. If that one-call map exceeds the configured Gemini prompt budget, the app falls back to provider-aware batching rather than failing the feature.
- Fallback token batching and merge checks use the selected task provider's budget (Gemini for Summary/Notes when routed there; Groq for Groq tasks and Quiz).
- With `PREGENERATE_STUDY_MATERIAL=1`, the evidence map is queued after indexing. Summary and Detailed Notes jobs are queued when the map completes. Job deduplication matches the user-triggered job route.
- Summary and Detailed Notes show incrementally streamed text in the loading panel. Polls request only the new text delta, not the entire partial result.
- Set the `GEMINI_*_TPM_BUDGET`, `RPM_BUDGET`, and `RPD_BUDGET` app-side caps according to the live AI Studio project limits. Do not treat the values in `.env.example` as Google quota guarantees.
- Quiz generation and its 15-chunk path are deliberately unchanged.
