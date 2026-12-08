# Background AI generation and provider quota coordination

## What changed

- Summary, Detailed Notes, and Quiz now start a durable generation job and return HTTP 202 immediately. The browser polls `GET /api/generation-jobs/{job_id}` for stage, progress, result, or failure.
- Jobs are stored in the same configured database used by generated-content caching: SQLite for local development and PostgreSQL for multi-instance Cloud Run deployments.
- Local development starts a real SQLite-safe worker pool (one thread per configured job slot). PostgreSQL row locks prevent two hosted instances from claiming the same task. A lease heartbeat makes jobs recoverable after a process restart.
- The local Groq scheduler and the Gemini scheduler admit up to two concurrent requests by default, while reserving input plus output tokens against provider-specific rolling TPM and RPM budgets. A capacity wait is periodically returned to the persistent job queue rather than surfaced as HTTP 503.
- Summary and Detailed Notes each use up to 50 RAG-importance-ranked chunks, with source-order coverage. One ranking is cached by lecture content and reused by both features and the shared lecture evidence map.
- When Gemini is configured, one shared evidence-map request is generated after indexing and reused by Summary and Detailed Notes. If that evidence map exceeds the configured single-request budget, provider-aware batching is used as a safe fallback. Summary and Detailed Notes stream partial output into job checkpoints; a retried task reuses completed generation checkpoints. Final content remains in the existing model/source-aware cache.
- PostgreSQL deployments use the database-coordinated Groq scheduler across Cloud Run instances. Gemini currently uses its own in-process scheduler and therefore should run as one API instance per Gemini key unless a shared provider-level limiter is added. Local SQLite runs use in-process schedulers for both providers; the job queue itself remains durable in SQLite.
- Cloud Run deployment defaults are now 20 concurrent HTTP requests per instance, one API instance per Gemini key, and always-allocated CPU so the background worker can run between HTTP requests. Adjust these values for the project's Cloud Run budget and observed load.

## Local setup

Keep `DATABASE_BACKEND=auto` or `DATABASE_BACKEND=sqlite`. Add these settings to `.env` if needed:

```env
GENERATION_JOB_WORKER_ENABLED=1
GENERATION_JOB_POLL_SECONDS=1.5
GENERATION_JOB_LEASE_SECONDS=300
GENERATION_MAX_CONCURRENT_JOBS=2
GENERATION_MAP_CONCURRENCY=2
GENERATION_MAX_ACTIVE_JOBS_PER_USER=3
GENERATION_MAX_ACTIVE_JOBS_TOTAL=30
GROQ_MAX_INFLIGHT_REQUESTS=2
GROQ_QUEUE_WAIT_SECONDS=120
GEMINI_TPM_BUDGET=120000
GEMINI_RPM_BUDGET=5
GEMINI_MAX_INFLIGHT_REQUESTS=2
GEMINI_QUEUE_WAIT_SECONDS=120
```

Run the API normally:

```powershell
python -m uvicorn api:app --reload --port 8000
```

## Cloud Run requirements

The supplied `scripts/deploy_cloud_run.ps1` is optional and is not needed for local development. Local use should leave `DATABASE_BACKEND=auto` or `sqlite`, leave `DATABASE_URL` blank, and run one Uvicorn process so its in-process provider schedulers are shared by all local workers.

The PostgreSQL job queue and Groq limiter coordinate instances. Gemini's in-process limiter does not coordinate across multiple hosted instances; keep one API instance for that provider or use conservative project-level caps. The Chroma/lecture data remains in the configured vector store. Do not deploy multi-instance generation with SQLite on an ephemeral Cloud Run filesystem.

## Endpoints

- `POST /api/lectures/{lecture_id}/summary/jobs` with `{ "refresh": false }`
- `POST /api/lectures/{lecture_id}/detailed-notes/jobs` with `{ "refresh": false }`
- `POST /api/lectures/{lecture_id}/quiz/jobs` with `{ "num_questions": 5, "refresh": false }`
- `GET /api/generation-jobs/{job_id}`

The original synchronous Summary, Detailed Notes, and Quiz endpoints remain available for backward compatibility. The updated frontend uses the background endpoints.
