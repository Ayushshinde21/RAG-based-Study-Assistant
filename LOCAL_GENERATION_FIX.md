# Local AI generation configuration

This project is intended to run locally with SQLite and ChromaDB. The local generation flow does not require Cloud Run, Redis, or PostgreSQL.

## Local environment

Keep your existing `.env` and `GROQ_API_KEY`. Confirm these settings exist (the code also supplies the same defaults):

```env
DATABASE_BACKEND=sqlite
DATABASE_URL=
VECTOR_STORE_BACKEND=chroma
GENERATION_JOB_WORKER_ENABLED=1
GENERATION_MAX_CONCURRENT_JOBS=2
GENERATION_MAP_CONCURRENCY=2
GROQ_MAX_INFLIGHT_REQUESTS=2
GROQ_TPM_BUDGET=6000
GROQ_TPD_BUDGET=180000
GROQ_RPM_BUDGET=24
GROQ_RPD_BUDGET=800
GROQ_QUEUE_WAIT_SECONDS=120
```

If your `.env` contains `GROQ_QUEUE_WAIT_SECONDS=1800` from an earlier configuration, the local scheduler now caps one wait attempt at 180 seconds. When capacity is still unavailable, a background job returns to the SQLite queue and retains its completed section checkpoints; quota waiting does not consume a generation retry.

## Start the application

Run this from the project root in the activated virtual environment:

```powershell
python -m uvicorn api:app --reload --port 8000
```

Open `http://127.0.0.1:8000`. The FastAPI process serves the frontend itself. If you use VS Code Live Server on `http://127.0.0.1:5500`, the frontend detects that port and automatically targets the FastAPI backend at `http://127.0.0.1:8000`.

Run only one Uvicorn process locally. The SQLite job queue is safe for the worker threads in that process, and all those threads share the in-memory Groq token limiter. Starting multiple independent Uvicorn processes would create independent in-memory quota counters.

## What changed

- The configured local generation concurrency now corresponds to actual worker threads.
- Up to two Groq requests can be in flight, but every request reserves estimated input and output tokens against the same rolling TPM/RPM budgets.
- Summary and Detailed Notes map stages generate at most two sections concurrently and restore source order before consolidation. Each finished section is checkpointed.
- If Groq capacity remains unavailable for a queue-wait interval, the job is rescheduled instead of being marked as a failed generation attempt.
- Legacy synchronous feature endpoints return HTTP 429 for local queue saturation rather than mislabeling it HTTP 503. The current frontend uses background job endpoints and retries temporary local API 5xx responses while checking job status.
- A local API middleware log records the request path and status for any remaining HTTP 5xx response.

The Groq provider still enforces its own account quotas. These changes improve local scheduling and prevent avoidable application-side 503 responses; they cannot increase the provider's actual 8K TPM allowance or guarantee that Groq itself will never return 429/503.
