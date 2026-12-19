---
title: Campus Study Desk
colorFrom: green
colorTo: blue
sdk: docker
app_port: 8080
pinned: false
---


# Campus Study Desk

Campus Study Desk is a lecture-based study assistant. It can transcribe supported recordings, index lecture passages, answer questions using retrieved material, prepare summaries and detailed notes, generate quizzes, and evaluate answers. Outputs can be incomplete or wrong, so check them against the original lecture and the source passages shown by the app.

**Hindi and other non-English audio:** Transcription/translation uses the locally hosted faster-whisper model. Hindi is translated to English with Whisper's `translate` task. This does not require a Sarvam API key or paid speech-transcription/translation API. The model runs on the application machine, so processing uses local CPU/RAM and may take longer for long recordings.

### Processing videos longer than three hours

For YouTube links, the API now tries available English captions before downloading audio. When `YOUTUBE_ENABLED=0` (the hosted default), caption-only processing is still attempted; if no usable English captions are available, the job returns a clear error rather than attempting an audio download. When audio download is enabled, unavailable captions fall back to transcription. Long English recordings are transcribed in five-minute windows so the application does not decode the entire recording into RAM at once. The progress stage updates while audio is split and transcribed.

Set `WHISPER_CHUNK_SECONDS` to a value from 60 to 900 to change the audio window size (default: `300`). Smaller windows reduce peak memory further; larger windows may reduce splitting overhead. CPU transcription without captions can still take a long time. For deployed services, configure a suitable request timeout or move heavy processing to a background worker.

**Deployment note:** Cloud Run request timeouts are limited to 60 minutes, so a long CPU transcription without captions can still outlast a single request. For those cases, use a durable background worker/job queue. The Docker deployment also limits uploads to 30 MB because Cloud Run HTTP/1 request bodies are limited to 32 MiB; use caption-supported YouTube links or run large local-file processing locally.

## Application interfaces

- `frontend/` contains the browser interface with the dashboard, lecture library, study workspace, faculty classroom management, student classroom enrollment, shared classroom learning materials, classroom announcements, student learning activity tracking, server-graded quiz attempts, faculty performance analytics, individual student progress views, CSV progress reports, AI weak-topic analysis, faculty-only question-paper drafts, classroom doubt Q&A, faculty intervention follow-up, privacy policy, and terms and conditions pages.
- `api.py` provides the FastAPI endpoints and can serve the browser interface from the same process.

## Run the FastAPI interface locally

1. Install a supported Python version and FFmpeg.
2. Create a virtual environment and install `requirements.txt`.
3. Copy `.env.example` to `.env` and fill in the keys for the features you enable. Keep `.env` out of Git.
4. From the repository root, run `uvicorn api:app --reload --port 8000`.
5. Open `http://127.0.0.1:8000`. The API serves the frontend from the same local process. If you instead open `frontend/index.html` through VS Code Live Server on port `5500`, the browser now automatically sends API requests to `http://127.0.0.1:8000`. Run one Uvicorn process locally so both process-wide provider schedulers are shared by all generation workers. Add `GEMINI_API_KEY` to `.env` before uploading a lecture to enable background Summary and Notes preparation.

Read `AUTH_AND_DATA_ACCESS.md`, `PHASE5_PART7_CLOUD_RUN.md`, and `LAUNCH_CHECKLIST.md` before deployment. The FastAPI interface includes account authentication, role checks, CSRF protection, and lecture/farm ownership checks. Local development defaults to SQLite and ChromaDB. Cloud Run staging can use PostgreSQL and pgvector by setting the backend environment variables and completing the documented migrations. The staging setup is not a horizontal-scale production certification: durable background processing, shared rate limiting, and cloud storage for original uploads/transcripts remain separate release requirements. Fill in the operator-specific legal details before launching.

## Account security and role-based data access

See [`AUTH_AND_DATA_ACCESS.md`](AUTH_AND_DATA_ACCESS.md) for account setup, role permissions, local run instructions, and production limitations. Student and faculty lecture ownership and legacy farmer farm-record ownership are checked by the API. Faculty classroom ownership and student membership are also checked server-side. Students can join classrooms using faculty-generated invitation codes during signup or later. Faculty can share their own processed lectures with enrolled classroom members and publish classroom announcements. Shared lecture access is checked on every request and is revoked when a resource is unshared or the student's classroom membership ends. For shared classroom lectures, the application records lecture opens, Summary and Detailed Notes access, quiz generation, and submitted quiz scores. Faculty can see only the activity feed and analytics for classrooms they own; private uploads and Chat conversation text are excluded. Quiz answer keys remain server-side until an attempt is submitted and graded. Phase 5 adds AI-assisted topic classification based on quiz-question content while retaining server-graded correctness, faculty-only question-paper drafts grounded in a shared faculty lecture, classroom Q&A visible to enrolled classmates, and transparent faculty intervention suggestions based on recorded learning evidence. See [`PHASE2_CLASSROOM_CONTENT.md`](PHASE2_CLASSROOM_CONTENT.md), [`PHASE3_ACTIVITY_AND_QUIZ_TRACKING.md`](PHASE3_ACTIVITY_AND_QUIZ_TRACKING.md), [`PHASE4_FACULTY_ANALYTICS.md`](PHASE4_FACULTY_ANALYTICS.md), and [`PHASE5_ACADEMIC_INTELLIGENCE.md`](PHASE5_ACADEMIC_INTELLIGENCE.md) for classroom resource access, activity tracking, quiz scoring, faculty analytics, progress reports, and Phase 5 academic-intelligence access models. Public registration offers Student and Faculty account types; administrator accounts are operator-created. Configure `ADMIN_EMAIL` and `ADMIN_PASSWORD` in an untracked `.env` before starting the server to bootstrap the administrator.
## AI provider setup

Set `GROQ_API_KEY` in the server `.env` for Chat and Quiz. When `GEMINI_API_KEY` is also configured and `AI_PROVIDER=auto`, Summary, Detailed Notes and the shared lecture evidence map use Gemini Flash. If the Gemini key or `google-genai` SDK is unavailable, those three features fall back to Groq. Quiz remains on Groq and its 15-chunk retrieval/generation behavior is unchanged. Never commit or package the real `.env` file.

Install `requirements.txt` locally (or `requirements-cloud.txt` in the Docker image); both include the `google-genai` SDK used by the Gemini provider. The current configuration uses `gemini-3.8-flash`; change `GEMINI_MODEL`, `GEMINI_SUMMARY_MODEL`, `GEMINI_DETAILED_NOTES_MODEL`, or `GEMINI_LECTURE_MAP_MODEL` to override it. The SDK's documented model and streaming interfaces are used by the provider adapter. See the [Google Gen AI Python SDK documentation](https://googleapis.github.io/python-genai/) for current SDK details.

Run `python scripts/check_groq.py` to check Groq key/model availability. Gemini authentication and model access are confirmed on the first Gemini API call. Check the live Gemini Rate Limits page for your project and set `GEMINI_TPM_BUDGET`, `GEMINI_RPM_BUDGET`, `GEMINI_TPD_BUDGET`, and `GEMINI_RPD_BUDGET` no higher than the limits shown there. The values in `.env.example` are app-side pacing defaults, not Google quota guarantees.

## Multilingual chat retrieval and answer language

Chat accepts English, Hindi, and Hinglish questions. In Auto mode, the answer language is detected from the current question: Devanagari Hindi receives a Hindi answer in Devanagari, Romanized Hindi receives a Hinglish answer in Latin script, and English receives an English answer. The English, Hindi, and Hinglish settings remain available as explicit overrides.

For Hindi/Hinglish retrieval, the chat path asks the existing Groq Chat model to create concise English retrieval-only variants while preserving technical terms, acronyms, identifiers, negation, and question intent. Both the student's original query and the English-normalized variant go through the existing dense retrieval + BM25 + RRF path; their rankings are fused before the existing CrossEncoder reranker. The original question remains unchanged in the generation prompt and chat history, and retrieved source labels/citations continue to refer to the original passages. If normalization is disabled, malformed, unavailable, or fails due to provider capacity, retrieval falls back to the original query without failing the chat request.

This is deliberately not an embedding-model or vector-schema migration. Existing ChromaDB/PostgreSQL vectors, collection dimensions, BM25 indexing, CrossEncoder configuration, lecture data, and saved conversations do not need to be rebuilt. Set RAG_MULTILINGUAL_QUERY_REWRITE=0 to disable the optional query-rewrite call. RAG_MULTILINGUAL_QUERY_MAX_OUTPUT_TOKENS bounds its output, and RAG_MULTILINGUAL_QUERY_CACHE_SIZE bounds the per-chat-engine in-memory cache.

## Summary and detailed-notes reliability

- Summary and Detailed Notes each select up to the 50 highest-priority chunks. Selection uses dense retrieval, BM25, RRF and CrossEncoder reranking, then preserves coverage across the full lecture and original source order. One content-fingerprinted ranking cache is shared by both features and the shared evidence-map pass.
- The context preview helper selects whole representative chunks and keeps beginning/end coverage under its character budget. Uploaded documents retain an `UPLOADED DOCUMENT` label.
- PostgreSQL chunk reads use a persistent insertion sequence. Existing PostgreSQL rows are migrated using source/file/chunk metadata where available; exact historical cross-file order cannot be recovered when those metadata fields were never stored.
- Generated summaries and notes are saved in the database with a source-content fingerprint. PostgreSQL shares that cache across app instances. Local SQLite mode writes `study_content.sqlite3`.
- `MAX_RUNTIME_LECTURES` controls the per-process runtime LRU (default `8`); `MAX_GENERATED_CONTENT_CACHE` controls in-memory generated-content cache entries (default `64`). `LLM_TIMEOUT_SECONDS` defaults to `180`.
- With Gemini enabled, one source-labelled evidence map is generated in the background after indexing and cached for reuse by Summary and Detailed Notes. The two outputs stream as they are generated. If the shared map is too large for one request, provider-aware batching is the fallback; token checks use Gemini's configured budget for Gemini tasks and Groq's budget for Groq tasks and Quiz.
- Local development starts a SQLite-backed worker pool (`GENERATION_MAX_CONCURRENT_JOBS=2` by default). Groq and Gemini have separate in-process schedulers, each reserving estimated input plus output tokens against its own configured rolling budgets. The Gemini scheduler is process-local; use one app instance per Gemini key unless a shared provider-level limiter is added. Groq retains its existing PostgreSQL-coordinated limiter where configured. Returned provider usage metadata reconciles token reservations when available.
- Quiz context is sampled across the full lecture, including later sections, and automatically reduces its representative chunk count until the entire quiz prompt fits the same token budget.
- When local Groq capacity is unavailable, a generation job is returned to the persistent queue without consuming a generation retry attempt. Local queue waits are capped at 180 seconds per attempt so a single waiting request cannot occupy a worker indefinitely. Legacy synchronous endpoints report queue saturation as HTTP 429, not HTTP 503; the current frontend uses background job endpoints and retries transient 5xx status-poll failures.
- `GROQ_DEFAULT_MAX_OUTPUT_TOKENS` defaults to `900`; summary, note-section, consolidation, quiz, and chat calls apply feature-specific output caps. The scheduler respects `Retry-After` and Groq token-reset headers after HTTP 429 responses, then retries transient failures with bounded backoff.
- Generated summary, Detailed Notes, and quiz outputs are persisted by lecture, content type, source fingerprint, model, and generation-cache version. A per-lecture/content lock prevents simultaneous requests from generating the same item twice; `refresh=true` can force summary/note regeneration, and the quiz API accepts `refresh: true` in its JSON body.
- The local scheduler is process-local. Run one Uvicorn process locally (the default command does this); worker threads within that process share the same quota controller. For multiple independent app processes sharing one Groq key, use a shared distributed token limiter because independent in-memory budgets cannot coordinate account quota.
- Groq GPT-OSS calls use `include_reasoning=false` and low reasoning by default. Gemini Flash uses `GEMINI_THINKING_LEVEL=low` by default. Quiz and Chat stay on the configured Groq models; Summary and Detailed Notes use Gemini when available.
- `[PERF]` log entries report selection, batching, model-generation and total Summary / Detailed Notes durations. Use these timings after deployment to compare against the desired ~1–1.5 minute Summary and ~3 minute Detailed Notes targets; those targets depend on provider latency, quota and lecture content.


## Persistent Study History

See [STUDY_HISTORY.md](STUDY_HISTORY.md) for saved summaries, detailed notes, Chat conversations, quiz sessions, data ownership, and migration behavior.
