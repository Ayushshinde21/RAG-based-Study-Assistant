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

- `frontend/` contains the browser interface with the dashboard, lecture library, study workspace, privacy policy, and terms and conditions pages.
- `api.py` provides the FastAPI endpoints and can serve the browser interface from the same process.
- `app.py` is a legacy Streamlit interface. Do not deploy it publicly for this app: it does not use the new account and ownership checks. The included Docker deployment starts the protected FastAPI website instead.

## Run the FastAPI interface locally

1. Install a supported Python version and FFmpeg.
2. Create a virtual environment and install `requirements.txt`.
3. Copy `.env.example` to `.env` and fill in the keys for the features you enable. Keep `.env` out of Git.
4. From the repository root, run `uvicorn api:app --reload --port 8000`.
5. Open `http://127.0.0.1:8000`.

Read `AUTH_AND_DATA_ACCESS.md`, `PHASE5_PART7_CLOUD_RUN.md`, and `LAUNCH_CHECKLIST.md` before deployment. The FastAPI interface includes account authentication, role checks, CSRF protection, and lecture/farm ownership checks. Local development defaults to SQLite and ChromaDB. Cloud Run staging can use PostgreSQL and pgvector by setting the backend environment variables and completing the documented migrations. The staging setup is not a horizontal-scale production certification: durable background processing, shared rate limiting, and cloud storage for original uploads/transcripts remain separate release requirements. Fill in the operator-specific legal details before launching.

## Account security and role-based data access

See [`AUTH_AND_DATA_ACCESS.md`](AUTH_AND_DATA_ACCESS.md) for account setup, role permissions, local run instructions, and production limitations. Student and faculty lecture ownership and legacy farmer farm-record ownership are checked by the API. Public registration offers Student and Faculty account types; administrator accounts are operator-created. Configure `ADMIN_EMAIL` and `ADMIN_PASSWORD` in an untracked `.env` before starting the server to bootstrap the administrator.
## Summary and detailed-notes reliability

- Summary and detailed-notes generation uses map-reduce over **all** stored source chunks. Context is split into bounded batches; the lecture tail and uploaded lecturer materials are not silently discarded by a single `[:max_chars]` slice.
- The context preview helper selects whole representative chunks and keeps beginning/end coverage under its character budget. Uploaded documents retain an `UPLOADED DOCUMENT` label.
- PostgreSQL chunk reads use a persistent insertion sequence. Existing PostgreSQL rows are migrated using source/file/chunk metadata where available; exact historical cross-file order cannot be recovered when those metadata fields were never stored.
- Generated summaries and notes are saved in the database with a source-content fingerprint. PostgreSQL shares that cache across app instances. Local SQLite mode writes `study_content.sqlite3`.
- `MAX_RUNTIME_LECTURES` controls the per-process runtime LRU (default `8`); `MAX_GENERATED_CONTENT_CACHE` controls in-memory generated-content cache entries (default `64`). `LLM_TIMEOUT_SECONDS` defaults to `180`.
- For `openai/gpt-oss-20b`, the Groq client uses `include_reasoning=false` and a validated `GROQ_REASONING_EFFORT` (`low`, `medium`, or `high`; default `medium`); Groq documents that GPT-OSS does not support `reasoning_format`.
