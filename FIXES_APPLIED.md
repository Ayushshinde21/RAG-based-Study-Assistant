# Reliability and archive-security fixes

This revision addresses the reported summary-quality, ordering, LLM reliability, cache, error-handling, test-coverage, and archive-security findings.

## Summary and detailed notes

- Both generators now process every stored source chunk through bounded map-reduce batches. The previous 15-chunk sample is retained only as a representative-context helper; it is not used to generate the final summary or detailed notes.
- `build_context_text` includes whole chunks only and prioritizes the beginning, end, and intermediate coverage when the preview budget is tight. It never slices a chunk at an arbitrary character offset.
- Each source type receives its own label, including `UPLOADED DOCUMENT`; unknown source types are not mislabeled as transcripts.
- Markdown normalization removes summary/notes preambles and preserves blank lines and whitespace inside fenced code blocks.
- Summary, detailed-note, and RAG chat LLM calls use the same bounded, status-code-aware retry helper.

## PostgreSQL ordering

- `study_chunks.sequence_index` is populated for existing rows during a one-time migration and uses a database sequence for newly inserted chunks. `get()` orders by `sequence_index, id`.
- A transaction-scoped advisory lock serializes the migration when multiple application instances start concurrently.
- Existing rows are reconstructed using source type, filename/source, and chunk-index metadata where available. Exact historical order across files cannot be recovered if the old rows did not retain ordering metadata; reprocess those lectures if exact order is essential.

## LLM configuration and reliability

- For `openai/gpt-oss` models, the Groq client uses `include_reasoning=false` and validated `GROQ_REASONING_EFFORT=low|medium|high`; it does not send `reasoning_format`. Other configured Groq models retain the previous hidden-reasoning setting.
- Default request timeout is now 180 seconds (`LLM_TIMEOUT_SECONDS`), configurable by environment variable.
- Transient HTTP status and connection/timeout failures are retried with bounded exponential backoff and `Retry-After` support. Authentication/client errors are not retried; retry decisions no longer depend on arbitrary numbers inside error-message text.

## Cache and API behaviour

- Summary and detailed-note outputs are persisted with a SHA-256 fingerprint of source content and metadata. Changed source content invalidates stale output. PostgreSQL mode shares this cache; SQLite mode uses `study_content.sqlite3` locally.
- `RUNTIME` is a bounded LRU controlled by `MAX_RUNTIME_LECTURES` (default 8). Evicting a runtime also releases its associated chat engines. In-memory summary/note caches are bounded by `MAX_GENERATED_CONTENT_CACHE` (default 64).
- `friendly_error` reads structured HTTP status attributes instead of matching arbitrary numbers in exception text.

## Frontend and tests

- The pinned MathJax 3.2.2 CDN script now has a SHA-256 Subresource Integrity value and anonymous CORS mode.
- Behavioural tests cover summary sampling/context assembly, full-chunk batching, uploaded-document labels, Markdown code fences/preambles, LRU eviction, persistent generated content, HTTP error classification, LLM retries, and Postgres ordering SQL.

## Sensitive data removed from this archive

- The bundled `auth.sqlite3` was removed because it contained account authentication data and a session CSRF token. It is intentionally not included in the distributable ZIP. Local startup creates a fresh database. If the exposed account is real, reset its password and revoke any remaining sessions as a precaution.

## Verification status

- Python compilation and dependency-independent tests pass.
- The full test runner cannot complete in an environment missing LangChain/Groq dependencies. Tests that require those packages are skipped or fail at import time until the project requirements are installed.
- No live Groq request or live PostgreSQL migration was run as part of this archive-level repair. Exercise the migration against a backed-up staging database before production rollout.

## Hindi transcription provider cost change

- Hindi audio is always processed with the existing local `faster-whisper` model using `language="hi"` and `task="translate"`; the result remains English transcript text with timestamps for the RAG pipeline.
- Removed Sarvam speech-to-text and text-translation API calls and removed their API-key/worker settings from `.env.example`. A previously configured `SARVAM_API_KEY` is ignored by the transcription router.
- Updated the privacy notice and documentation so they no longer claim that recording audio is sent to Sarvam.
- Added regression tests proving that a stale Sarvam key cannot switch Hindi transcription back to the paid API.
- No summary, note-generation, Postgres ordering, cache, LLM retry, API error handling, or archive-security fixes were changed by this provider update.
