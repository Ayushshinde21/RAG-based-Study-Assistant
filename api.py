"""
Campus Study Desk - FastAPI backend.

Put this file in the project root, next to main.py / core / utils / features,
so the existing imports and the chroma_db/ and transcripts/ folders keep working.

Run locally:   uvicorn api:app --reload --port 8000
API docs:      http://127.0.0.1:8000/docs
"""
import gc
import hashlib
from collections import OrderedDict
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import auth_store
from storage import classrooms as classroom_store
from storage import classroom_content as classroom_content_store
from storage import activity as activity_store
from storage import analytics as analytics_store
from storage import phase5 as phase5_store
from storage import study_history as study_history_store

ALLOWED_EXTENSIONS = {"mp4", "mkv", "avi", "mov", "webm", "mp3", "wav", "m4a", "ogg", "flac"}
REFERENCE_EXTENSIONS = {"pdf", "docx", "pptx", "txt", "md"}
# Cloud Run rejects HTTP/1 request bodies over 32 MiB, so the hosted default is 30.
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "200"))
MAX_REFERENCE_FILE_MB = int(os.getenv("MAX_REFERENCE_FILE_MB", "15"))
MAX_REFERENCE_FILES = 5
MAX_DOCUMENT_FILES = int(os.getenv("MAX_DOCUMENT_FILES", "5"))
MAX_DOCUMENT_FILE_MB = int(os.getenv("MAX_DOCUMENT_FILE_MB", str(MAX_REFERENCE_FILE_MB)))
MAX_DOCUMENT_TEXT_CHARS = int(os.getenv("MAX_DOCUMENT_TEXT_CHARS", "250000"))
MAX_REFERENCE_TEXT_CHARS = 250_000
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
TITLES_PATH = "lecture_titles.json"
# YouTube blocks downloads from cloud servers (HTTP 403), so the hosted build sets this to 0.
YOUTUBE_ENABLED = os.getenv("YOUTUBE_ENABLED", "1") == "1"

@asynccontextmanager
async def lifespan(_app):
    if os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower() == "postgres":
        from core.vector_store import initialize_vector_store
        initialize_vector_store()
    from storage.generation_jobs import initialize_generation_jobs
    initialize_generation_jobs()
    from storage.database import postgres_enabled
    if postgres_enabled():
        from storage.groq_limiter import initialize_groq_limiter
        initialize_groq_limiter()
    # On Cloud Run (WARMUP=1) load every model before the first request.
    if os.getenv("WARMUP") == "1":
        import utils.transcriber  # noqa: F401
        import core.reranker      # noqa: F401
        from core.vector_store import get_embeddings
        get_embeddings()
    stop_event = threading.Event()
    workers: list[threading.Thread] = []
    worker_enabled = os.getenv("GENERATION_JOB_WORKER_ENABLED", "1") == "1"
    worker_count = max(1, min(4, GENERATION_MAX_CONCURRENT_JOBS))
    if worker_enabled:
        for worker_index in range(worker_count):
            worker = threading.Thread(
                target=_generation_worker_loop,
                args=(stop_event,),
                name=f"generation-job-worker-{worker_index + 1}",
                daemon=True,
            )
            worker.start()
            workers.append(worker)
        LOGGER.info(
            "Started %s local generation workers (max running jobs=%s)",
            len(workers),
            GENERATION_MAX_CONCURRENT_JOBS,
        )
    try:
        yield
    finally:
        stop_event.set()
        for worker in workers:
            if worker.is_alive():
                worker.join(timeout=5)


app = FastAPI(title="Campus Study Desk API", lifespan=lifespan)

origins = [o.strip() for o in os.getenv(
    "FRONTEND_ORIGINS", "http://127.0.0.1:5500,http://localhost:5500"
).split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    allow_credentials=True,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception:
        LOGGER.exception("Unhandled local API error for %s %s", request.method, request.url.path)
        raise
    if response.status_code >= 500:
        LOGGER.error(
            "Local API returned HTTP %s for %s %s",
            response.status_code,
            request.method,
            request.url.path,
        )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


SESSION_COOKIE = "campus_session"
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
LOGIN_RATE_WINDOW_SECONDS = 300
LOGIN_RATE_LIMIT = 12
MAX_TRACKED_AUTH_CLIENTS = 10_000
LOGIN_ATTEMPT_LOCK = threading.Lock()
MODEL_REQUESTS: dict[int, list[float]] = {}
MODEL_REQUEST_WINDOW_SECONDS = max(10, int(os.getenv("MODEL_REQUEST_WINDOW_SECONDS", "60")))
MODEL_REQUEST_RATE_LIMIT = max(1, int(os.getenv("MODEL_REQUEST_RATE_LIMIT", "30")))
MAX_TRACKED_MODEL_USERS = 10_000
MODEL_REQUEST_LOCK = threading.Lock()
LOGGER = logging.getLogger("campus_study_desk")

MAX_ACTIVE_JOBS_PER_USER = max(1, int(os.getenv("MAX_ACTIVE_JOBS_PER_USER", "2")))
MAX_ACTIVE_JOBS_TOTAL = max(1, int(os.getenv("MAX_ACTIVE_JOBS_TOTAL", "12")))
MAX_RETAINED_JOBS = max(20, int(os.getenv("MAX_RETAINED_JOBS", "500")))
JOB_RETENTION_SECONDS = max(3600, int(os.getenv("JOB_RETENTION_SECONDS", "86400")))
JOB_LOCK = threading.RLock()


def validate_session_cookie_security(app_environment: str, secure_cookie: bool) -> None:
    """Fail closed if a production deployment would issue non-Secure cookies."""
    if app_environment in {"prod", "production"} and not secure_cookie:
        raise RuntimeError(
            "SESSION_COOKIE_SECURE=1 is required when APP_ENV is production."
        )


validate_session_cookie_security(APP_ENV, SESSION_COOKIE_SECURE)


def allow_auth_attempt(client_id: str, now: float | None = None) -> bool:
    """Bounded per-process auth throttle; use shared storage for multi-instance deployments."""
    current = time.time() if now is None else now
    key = (client_id or "unknown")[:128]
    cutoff = current - LOGIN_RATE_WINDOW_SECONDS
    with LOGIN_ATTEMPT_LOCK:
        for known_key, timestamps in list(LOGIN_ATTEMPTS.items()):
            active = [stamp for stamp in timestamps if stamp > cutoff]
            if active:
                LOGIN_ATTEMPTS[known_key] = active
            else:
                LOGIN_ATTEMPTS.pop(known_key, None)

        attempts = LOGIN_ATTEMPTS.get(key, [])
        if len(attempts) >= LOGIN_RATE_LIMIT:
            return False
        attempts.append(current)
        LOGIN_ATTEMPTS[key] = attempts

        if len(LOGIN_ATTEMPTS) > MAX_TRACKED_AUTH_CLIENTS:
            oldest_keys = sorted(
                LOGIN_ATTEMPTS,
                key=lambda item: LOGIN_ATTEMPTS[item][-1] if LOGIN_ATTEMPTS[item] else 0,
            )
            for old_key in oldest_keys[: len(LOGIN_ATTEMPTS) - MAX_TRACKED_AUTH_CLIENTS]:
                LOGIN_ATTEMPTS.pop(old_key, None)
    return True


def clear_auth_attempts(client_id: str) -> None:
    key = (client_id or "unknown")[:128]
    with LOGIN_ATTEMPT_LOCK:
        LOGIN_ATTEMPTS.pop(key, None)


def enforce_model_request_limit(user_id: int, now: float | None = None) -> None:
    """Bound model-backed requests per authenticated user within this process."""
    current = time.time() if now is None else now
    cutoff = current - MODEL_REQUEST_WINDOW_SECONDS
    user_key = int(user_id)
    with MODEL_REQUEST_LOCK:
        for known_user, timestamps in list(MODEL_REQUESTS.items()):
            active = [stamp for stamp in timestamps if stamp > cutoff]
            if active:
                MODEL_REQUESTS[known_user] = active
            else:
                MODEL_REQUESTS.pop(known_user, None)

        attempts = MODEL_REQUESTS.get(user_key, [])
        if len(attempts) >= MODEL_REQUEST_RATE_LIMIT:
            raise HTTPException(
                429,
                "You've reached the AI request limit. Wait a moment before trying again.",
            )
        attempts.append(current)
        MODEL_REQUESTS[user_key] = attempts

        if len(MODEL_REQUESTS) > MAX_TRACKED_MODEL_USERS:
            oldest_users = sorted(
                MODEL_REQUESTS,
                key=lambda item: MODEL_REQUESTS[item][-1] if MODEL_REQUESTS[item] else 0,
            )
            for old_user in oldest_users[: len(MODEL_REQUESTS) - MAX_TRACKED_MODEL_USERS]:
                MODEL_REQUESTS.pop(old_user, None)


def current_user(request: Request) -> dict:
    session = auth_store.get_session(request.cookies.get(SESSION_COOKIE))
    if not session:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    request.state.csrf_token = session["csrf_token"]
    return session["user"]


def require_roles(*roles: str):
    def dependency(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Your account does not have permission to do that.")
        return user
    return dependency


STUDENT_OR_ADMIN = require_roles("student", "faculty", "admin")
FARMER_ONLY = require_roles("farmer")
ADMIN_ONLY = require_roles("admin")


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    if request.method in {"POST", "PATCH", "DELETE", "PUT"} and request.url.path.startswith("/api/"):
        public_auth_routes = {"/api/auth/login", "/api/auth/register"}
        if request.url.path not in public_auth_routes and request.cookies.get(SESSION_COOKIE):
            session = auth_store.get_session(request.cookies.get(SESSION_COOKIE))
            supplied = request.headers.get("x-csrf-token", "")
            if not session or not supplied or not secrets_compare(supplied, session["csrf_token"]):
                return JSONResponse(status_code=403, content={"detail": "Your security token is missing or expired. Refresh the page and try again."})
    return await call_next(request)


def secrets_compare(left: str, right: str) -> bool:
    import hmac
    return hmac.compare_digest(left, right)


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=auth_store.SESSION_TTL_SECONDS,
        httponly=True, secure=SESSION_COOKIE_SECURE, samesite="strict", path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True,
                           secure=SESSION_COOKIE_SECURE, samesite="strict")


def lecture_belongs_to_user(lecture: dict, user: dict) -> bool:
    if user["role"] == "admin":
        return True
    if user["role"] not in ("student", "faculty"):
        return False
    try:
        return lecture.get("owner_user_id") is not None and int(lecture["owner_user_id"]) == int(user["id"])
    except (TypeError, ValueError):
        return False


def require_owned_lecture_access(lecture_id: str, user: dict) -> dict:
    """Return a lecture only when the caller owns it (or is an admin).

    Resolve through the shared access guard first so all lecture lookups use
    the same access path. Then apply the stricter ownership requirement for
    destructive or metadata-changing operations.
    """
    lecture = require_lecture_access(lecture_id, user)
    if not lecture_belongs_to_user(lecture, user):
        raise HTTPException(404, "Lecture not found")
    return lecture


def require_lecture_access(lecture_id: str, user: dict) -> dict:
    """Allow owners, admins, and students enrolled in a classroom sharing it."""
    from core.vector_store import get_lecture
    lecture = get_lecture(lecture_id)
    if not lecture:
        raise HTTPException(404, "Lecture not found")
    if lecture_belongs_to_user(lecture, user):
        return lecture
    owner_user_id = lecture.get("owner_user_id")
    if user.get("role") == "student" and owner_user_id is not None:
        try:
            shared = classroom_content_store.student_has_shared_lecture_access(
                user["id"], lecture_id, int(owner_user_id)
            )
        except (TypeError, ValueError):
            shared = False
        if shared:
            return lecture
    # Use 404 rather than confirming that another user's lecture exists.
    raise HTTPException(404, "Lecture not found")

# ── In-memory state (replaces st.session_state) ──────────────────────────────
JOBS: dict[str, dict] = {}                 # job_id -> progress of a processing run
RUNTIME: OrderedDict[str, dict] = OrderedDict()  # LRU: lecture_id -> {docs, dense, bm25}
ENGINES: dict[tuple, object] = {}          # (lecture_id, user_id, session_id) -> isolated RAGEngine
SUMMARIES: OrderedDict[str, tuple[str, str]] = OrderedDict()
DETAILED_NOTES: OrderedDict[str, tuple[str, str]] = OrderedDict()
PROCESS_LOCK = threading.Semaphore(1)      # one heavy pipeline at a time (protects RAM)
LOAD_LOCK = threading.Lock()
TITLE_LOCK = threading.Lock()
ENGINE_LOCK = threading.RLock()
RUNTIME_LOCK = threading.RLock()
MAX_ENGINES = 200
MAX_RUNTIME_LECTURES = max(1, int(os.getenv("MAX_RUNTIME_LECTURES", "8")))
MAX_GENERATED_CONTENT_CACHE = max(1, int(os.getenv("MAX_GENERATED_CONTENT_CACHE", "64")))
GENERATION_LOCKS: dict[tuple[str, str], threading.Lock] = {}
GENERATION_LOCKS_LOCK = threading.Lock()
GENERATION_CACHE_VERSION = "2026-12-07-rag-hybrid-importance-top50-top100-v2"
SUMMARY_NOTES_CACHE_VERSION = "2026-12-07-gemini-shared-map-progressive-top50-v5"
LECTURE_MAP_CACHE_VERSION = "2026-12-07-shared-evidence-map-top50-v2"
GENERATION_JOB_POLL_SECONDS = max(0.25, float(os.getenv("GENERATION_JOB_POLL_SECONDS", "1.5")))
GENERATION_JOB_LEASE_SECONDS = max(120, int(os.getenv("GENERATION_JOB_LEASE_SECONDS", "300")))
GENERATION_MAX_CONCURRENT_JOBS = max(1, min(4, int(os.getenv("GENERATION_MAX_CONCURRENT_JOBS", "2"))))


# ── Helpers ──────────────────────────────────────────────────────────────────
def redact(text) -> str:
    text = str(text)
    for name, value in os.environ.items():
        if value and len(value) >= 8 and any(t in name.upper() for t in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            text = text.replace(value, "[hidden]")
    return text


def _exception_status_code(exc: Exception) -> int | None:
    """Read an HTTP status from structured exception fields, never message substrings."""
    candidates = (exc, getattr(exc, "response", None), getattr(exc, "__cause__", None))
    for candidate in candidates:
        if candidate is None:
            continue
        status = getattr(candidate, "status_code", None)
        if status is None:
            status = getattr(candidate, "status", None)
        if status is None:
            status = getattr(candidate, "code", None)
        try:
            if status is not None:
                return int(status)
        except (TypeError, ValueError):
            continue
    return None


def friendly_error(exc: Exception) -> str:
    """Return an actionable, safe message without exposing credentials or prompts."""
    msg = redact(exc)
    low = msg.lower()
    status_code = _exception_status_code(exc)

    if "forbidden" in low and any(term in low for term in ("download", "youtube", "video")):
        return "The download was refused (HTTP 403). Try another video, or upload the recording as a file."
    if status_code == 403 and any(term in low for term in ("download", "youtube", "video")):
        return "The download was refused (HTTP 403). Try another video, or upload the recording as a file."
    is_gemini_error = "gemini" in low or "google" in exc.__class__.__module__.lower()
    if is_gemini_error and ("api key" in low or "api_key" in low or status_code == 401):
        return "Gemini authentication failed. Check GEMINI_API_KEY in the server .env or Secret Manager, then restart/redeploy."
    if "groq_api_key is missing" in low or "groq_api_key not found" in low:
        return "Groq is not configured on the server. Set GROQ_API_KEY in the server environment or Secret Manager, then restart/redeploy."
    if status_code == 401 or "unauthorized" in low or "invalid api key" in low:
        if is_gemini_error:
            return "Gemini authentication failed (HTTP 401). Replace GEMINI_API_KEY with an active key, then restart/redeploy."
        return "Groq authentication failed (HTTP 401). Replace GROQ_API_KEY with an active Groq API key in the server environment or Secret Manager, then restart/redeploy."
    if status_code == 403:
        provider = "Gemini" if is_gemini_error else "Groq"
        return f"{provider} refused access to this request (HTTP 403). Check the key's project permissions and model access."
    if status_code == 400:
        if is_gemini_error:
            return "Gemini rejected the request configuration (HTTP 400). Check the selected GEMINI_*_MODEL setting and generation token limits in .env."
        return "Groq rejected the request configuration (HTTP 400). Check GROQ_MODEL or the feature-specific GROQ_*_MODEL setting and its reasoning-effort configuration in .env."
    if status_code == 404:
        if is_gemini_error:
            return "The selected Gemini model was not found (HTTP 404). Check GEMINI_MODEL and the feature-specific GEMINI_*_MODEL setting in .env."
        return "The selected Groq model was not found (HTTP 404). Check GROQ_MODEL and the feature-specific GROQ_SUMMARY_MODEL, GROQ_DETAILED_NOTES_MODEL, GROQ_QUIZ_MODEL, and GROQ_CHAT_MODEL settings in .env."
    if status_code == 413:
        return "The lecture context is too large for the AI request. Reduce the source size or split the lecture into smaller parts."
    provider = "Gemini" if is_gemini_error else "Groq"
    if "requestbudgeterror" in exc.__class__.__name__.lower():
        return f"The app's daily {provider} request safety budget has been reached. Your lecture data is safe; retry after the daily request window resets."
    if "daily" in low and "token" in low:
        return f"The app's daily {provider} token safety budget has been reached. Your lecture data is safe; retry after the daily token window resets."
    if "tokenbudgeterror" in exc.__class__.__name__.lower() or "configured per-minute request budget" in low:
        return f"A single AI request could not fit the configured {provider} token budget, even after safe context splitting. Your lecture source is unchanged; reduce the requested output size or split an unusually large source file."
    if exc.__class__.__name__ == "GenerationQueueBusy":
        return "The AI generation queue is busy. Your lecture data is unchanged; please retry shortly."
    if status_code == 429 or "rate limit" in low or "quota" in low:
        provider = "Gemini" if is_gemini_error else "Groq"
        return f"{provider}'s rate limit or quota was reached. The app will pace requests automatically; please retry after the provider reset."
    if status_code in {500, 502, 503, 504}:
        provider = "Gemini" if is_gemini_error else "Groq"
        return f"{provider} is temporarily unavailable. Please retry in a few minutes."
    if "api key" in low or "api_key" in low:
        if is_gemini_error:
            return "Gemini authentication failed. Check that GEMINI_API_KEY is active and configured on the server."
        return "Groq authentication failed. Check that GROQ_API_KEY is active and configured on the server."
    if "ffmpeg" in low:
        return "Audio processing could not start. Verify that FFmpeg is installed and available on the server."
    if "no audio could be extracted" in low:
        return "No audio could be extracted from this recording. Try another file or format."
    if "nearly empty" in low or "recording may be silent" in low or "transcription came back empty" in low:
        return "No usable speech was detected. Check that the recording contains clear audio and try again."
    if "ocr is required" in low or "scanned or image-only" in low:
        return "This PDF contains no selectable text. OCR is required before it can be indexed."
    if "no documents could be indexed" in low:
        return "No documents could be indexed. Check that the uploaded files contain readable text."
    if "no readable text" in low or "no readable document text" in low or "no searchable chunks" in low:
        return "No readable document text was found. Check the file and try again."
    if "unsupported document format" in low or "unsupported file type" in low:
        return "This document format is not supported. Upload a PDF, DOCX, PPTX, TXT, or Markdown file."
    if "youtube audio downloading is disabled" in low:
        return "This server cannot download YouTube audio. Try a video with captions or upload the recording."

    LOGGER.warning("Suppressed internal error details (%s)", exc.__class__.__name__)
    return "An unexpected processing error occurred. Please try again. If it continues, contact support."


def valid_youtube_url(url: str) -> bool:
    url = (url or "").strip()
    if not url or len(url) > 500 or re.search(r"\s", url):
        return False
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or host not in YT_HOSTS:
        return False
    if host.endswith("youtu.be"):
        return bool(p.path.strip("/"))
    return bool(parse_qs(p.query).get("v")) or p.path.startswith(("/shorts/", "/embed/", "/live/"))


def load_titles() -> dict:
    try:
        with open(TITLES_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def save_titles(titles: dict):
    with open(TITLES_PATH, "w", encoding="utf-8") as f:
        json.dump(titles, f, indent=2)


def with_title(lecture: dict) -> dict:
    out = dict(lecture)
    if os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower() == "postgres":
        out["title"] = lecture.get("title", "Untitled lecture")
    else:
        out["title"] = load_titles().get(lecture["id"], lecture.get("title", "Untitled lecture"))
    return out


def _record_student_activity(
    user: dict, lecture_id: str, event_type: str, *, event_key: str | None = None,
    lecture: dict | None = None, metadata: dict | None = None,
) -> int:
    """Best-effort, privacy-minimised classroom activity recording.

    Activity storage must never make an existing study operation fail. Only
    student activity is recorded, and storage only writes rows for classrooms
    that currently share the lecture with that student.
    """
    if user.get("role") != "student":
        return 0
    safe_metadata = dict(metadata or {})
    title = ""
    try:
        if lecture:
            title = str(with_title(lecture).get("title") or "")
        if title:
            safe_metadata["lecture_title"] = title[:200]
        return activity_store.record_activity(
            int(user["id"]), str(lecture_id), event_type,
            event_key=event_key, metadata=safe_metadata,
        )
    except Exception:
        LOGGER.exception("Could not record student activity (%s) for lecture %s", event_type, lecture_id)
        return 0


def _persist_user_study_material(
    user: dict, lecture_id: str, lecture: dict | None, docs: list, material_type: str, content: str,
) -> bool:
    """Save a personal durable copy without changing the shared generation cache."""
    try:
        from storage.generated_content import documents_fingerprint
        title = str(with_title(lecture or {}).get("title") or "Untitled lecture") if lecture else "Untitled lecture"
        study_history_store.save_study_material(
            int(user["id"]), str(lecture_id), title, material_type,
            documents_fingerprint(docs), content,
        )
        return True
    except Exception:
        LOGGER.exception("Could not persist %s history for user %s and lecture %s", material_type, user.get("id"), lecture_id)
        return False


def cache_runtime(lecture_id: str, runtime: dict) -> None:
    """Insert a lecture runtime into the bounded LRU and release evicted engines."""
    evicted_lecture_ids = []
    with RUNTIME_LOCK:
        RUNTIME[str(lecture_id)] = runtime
        RUNTIME.move_to_end(str(lecture_id))
        while len(RUNTIME) > MAX_RUNTIME_LECTURES:
            evicted_id, _ = RUNTIME.popitem(last=False)
            evicted_lecture_ids.append(evicted_id)

    # Never hold RUNTIME_LOCK while taking ENGINE_LOCK: get_engine can acquire
    # them in the opposite order when loading a lecture for the first time.
    if evicted_lecture_ids:
        with ENGINE_LOCK:
            for evicted_id in evicted_lecture_ids:
                for key in [key for key in ENGINES if key[0] == evicted_id]:
                    ENGINES.pop(key, None)


def _get_cached_generated(cache, lecture_id: str, source_hash: str) -> str | None:
    with RUNTIME_LOCK:
        item = cache.get(str(lecture_id))
        if item and item[0] == source_hash:
            cache.move_to_end(str(lecture_id))
            return item[1]
    return None


def _set_cached_generated(cache, lecture_id: str, source_hash: str, content: str) -> None:
    with RUNTIME_LOCK:
        cache[str(lecture_id)] = (source_hash, content)
        cache.move_to_end(str(lecture_id))
        while len(cache) > MAX_GENERATED_CONTENT_CACHE:
            cache.popitem(last=False)


def _generation_task_for_content_kind(content_kind: str) -> str:
    kind = str(content_kind or "").strip().lower()
    if kind == "summary":
        return "summary"
    if kind == "detailed_notes":
        return "detailed_notes"
    if kind == "lecture_map":
        return "lecture_map"
    if kind.startswith("quiz"):
        return "quiz"
    return "chat"


def _generation_model_config(content_kind: str) -> dict[str, str]:
    from core.llm import get_task_config

    return get_task_config(_generation_task_for_content_kind(content_kind))


def get_or_generate_content(lecture_id: str, content_kind: str, docs: list, generator,
                            refresh: bool = False, before_generate=None) -> str:
    """Use a model-aware persistent cache and prevent duplicate concurrent generation."""
    from storage.generated_content import (
        documents_fingerprint,
        get_generated_content,
        save_generated_content,
    )

    source_hash = documents_fingerprint(docs)
    model_config = _generation_model_config(content_kind)
    fingerprint_source = "|".join((
        source_hash,
        str(content_kind),
        model_config["task"],
        model_config.get("provider", "groq"),
        model_config["model"],
        model_config["reasoning_effort"],
        SUMMARY_NOTES_CACHE_VERSION if content_kind in {"summary", "detailed_notes"} else (
            LECTURE_MAP_CACHE_VERSION if content_kind == "lecture_map" else GENERATION_CACHE_VERSION
        ),
    ))
    cache_hash = hashlib.sha256(fingerprint_source.encode("utf-8")).hexdigest()
    cache = SUMMARIES if content_kind == "summary" else DETAILED_NOTES if content_kind == "detailed_notes" else None

    lock_key = (str(lecture_id), str(content_kind))
    with GENERATION_LOCKS_LOCK:
        generation_lock = GENERATION_LOCKS.setdefault(lock_key, threading.Lock())

    # Recheck both caches after taking the per-lecture lock. A parallel request
    # may have completed the same generation while this request was waiting.
    with generation_lock:
        if not refresh:
            cached = _get_cached_generated(cache, lecture_id, cache_hash) if cache is not None else None
            if cached is not None:
                return cached
            persisted = get_generated_content(lecture_id, content_kind, cache_hash)
            if persisted is not None:
                if cache is not None:
                    _set_cached_generated(cache, lecture_id, cache_hash, persisted)
                return persisted

        if before_generate is not None:
            before_generate()
        content = generator(docs)
        if not content or not str(content).strip():
            raise RuntimeError(f"Generated {content_kind.replace('_', ' ')} content was empty.")
        content = str(content)
        save_generated_content(lecture_id, content_kind, cache_hash, content)
        if cache is not None:
            _set_cached_generated(cache, lecture_id, cache_hash, content)
        return content


def _full_lecture_generation_covers(docs: list) -> bool:
    """True when Summary and Detailed Notes will each read the complete lecture themselves.

    On the Gemini route they then do not use the shared evidence map, so building it
    would only spend a model request. Mirrors the eligibility rules in
    features.summarizer and features.detailed_notes.
    """
    from core.llm import get_task_provider, is_gemini_ready

    def enabled(name: str) -> bool:
        return os.getenv(name, "1").strip().lower() not in {"0", "false", "no", "off"}

    def limit(name: str, default: int, minimum: int, maximum: int) -> int:
        try:
            return max(minimum, min(int(os.getenv(name, str(default))), maximum))
        except (TypeError, ValueError):
            return default

    if not (enabled("SUMMARY_FULL_LECTURE") and enabled("DETAILED_NOTES_FULL_LECTURE")):
        return False
    if (
        get_task_provider("summary") != "gemini"
        or get_task_provider("detailed_notes") != "gemini"
        or not is_gemini_ready()
    ):
        return False

    from features.summarizer import _full_lecture_text
    summary_chars = len(_full_lecture_text(docs))
    notes_chars = sum(len(doc.page_content or "") for doc in docs if (doc.page_content or "").strip())
    return (
        0 < summary_chars <= limit("SUMMARY_FULL_MAX_CHARS", 250_000, 20_000, 800_000)
        and 0 < notes_chars <= limit("DETAILED_NOTES_FULL_MAX_CHARS", 400_000, 50_000, 1_500_000)
    )


def _get_shared_lecture_map(lecture_id: str, docs: list, runtime: dict, owner_user_id: int | None = None, *, on_progress=None):
    """Return the reusable Gemini evidence map, or None for safe legacy fallback."""
    from core.llm import get_task_provider, is_gemini_ready

    if get_task_provider("lecture_map") != "gemini" or not is_gemini_ready():
        return None
    try:
        if _full_lecture_generation_covers(docs):
            LOGGER.info(
                "Shared lecture map skipped for %s: Summary and Detailed Notes read the complete lecture",
                lecture_id,
            )
            return None
    except Exception:
        LOGGER.exception("Could not decide whether the shared lecture map is needed; building it")
    from features.lecture_map import build_lecture_map, lecture_map_is_eligible
    if not lecture_map_is_eligible(
        docs,
        dense_retriever=runtime.get("dense"),
        bm25_retriever=runtime.get("bm25"),
    ):
        LOGGER.warning("Shared lecture map skipped for %s: selected material exceeds the configured input cap", lecture_id)
        return None

    try:
        return get_or_generate_content(
            lecture_id,
            "lecture_map",
            docs,
            lambda source_docs: build_lecture_map(
                source_docs,
                dense_retriever=runtime.get("dense"),
                bm25_retriever=runtime.get("bm25"),
                on_progress=on_progress,
            ),
            before_generate=(lambda: enforce_model_request_limit(owner_user_id)) if owner_user_id is not None else None,
        )
    except Exception as exc:
        message = str(exc).lower()
        if exc.__class__.__name__ == "TokenBudgetError" or (
            isinstance(exc, ValueError)
            and "gemini_map_max_input_chars" in message
        ):
            LOGGER.warning(
                "Shared evidence map not used for %s because it exceeds the single-request budget; "
                "using provider-aware batched generation instead",
                lecture_id,
            )
            return None
        raise


def _generation_job_partial(job_id: str):
    """Throttle checkpoint writes while streaming partial Markdown to the job-status API."""
    from storage.generation_jobs import save_generation_checkpoint

    lock = threading.Lock()
    pieces: list[str] = []
    saved_chars = 0
    last_saved = time.monotonic()

    def flush(force: bool = False) -> None:
        nonlocal saved_chars, last_saved
        with lock:
            current = "".join(pieces)
            now = time.monotonic()
            if force or len(current) - saved_chars >= 350 or now - last_saved >= 0.65:
                save_generation_checkpoint(job_id, "partial-output", current)
                saved_chars = len(current)
                last_saved = now

    def publish(token: str) -> None:
        with lock:
            pieces.append(str(token))
        flush()

    def reset() -> None:
        nonlocal saved_chars, last_saved
        with lock:
            pieces.clear()
            saved_chars = 0
            last_saved = time.monotonic()
            save_generation_checkpoint(job_id, "partial-output", "")

    publish.flush = lambda: flush(force=True)
    publish.reset = reset
    return publish


def _generation_job_dedupe_key(owner_user_id: int, lecture_id: str, job_type: str, lecture: dict) -> str:
    """Use exactly the same source/model fingerprint for UI and pre-generated jobs."""
    source_identity = json.dumps({
        "id": lecture.get("id"),
        "collection_name": lecture.get("collection_name"),
        "created_at": lecture.get("created_at"),
        "num_chunks": lecture.get("num_chunks"),
        "source_files": lecture.get("source_files") or [],
    }, sort_keys=True, ensure_ascii=False, default=str)
    source_hash = hashlib.sha256(source_identity.encode("utf-8")).hexdigest()
    model_config = _generation_model_config(job_type)
    dedupe_payload = "|".join((
        str(owner_user_id), str(lecture_id), job_type, source_hash,
        model_config["task"], model_config.get("provider", "groq"),
        model_config["model"], model_config["reasoning_effort"],
    ))
    return hashlib.sha256(dedupe_payload.encode("utf-8")).hexdigest()


def _queue_job_for_lecture(lecture_id: str, owner_user_id: int, job_type: str) -> None:
    from core.vector_store import get_lecture
    from storage.generation_jobs import create_generation_job

    lecture = get_lecture(lecture_id)
    if not lecture:
        raise RuntimeError("The lecture is not available for background preparation.")
    dedupe = _generation_job_dedupe_key(owner_user_id, lecture_id, job_type, lecture)
    create_generation_job(
        owner_user_id=int(owner_user_id), lecture_id=str(lecture_id),
        job_type=job_type, request={"refresh": False}, dedupe_key=dedupe,
    )


def _queue_lecture_map_preparation(lecture_id: str, owner_user_id: int) -> None:
    """Kick off shared evidence-map preparation immediately after indexing."""
    if os.getenv("PREGENERATE_STUDY_MATERIAL", "1").strip() != "1":
        return
    try:
        from core.llm import get_task_provider, is_gemini_ready
        if get_task_provider("lecture_map") != "gemini" or not is_gemini_ready():
            return
        _queue_job_for_lecture(lecture_id, owner_user_id, "lecture_map")
        LOGGER.info("Queued shared lecture-map preparation for lecture %s", lecture_id)
    except Exception:
        # Background preparation must never turn a successful upload into a failed upload.
        LOGGER.exception("Could not queue shared lecture-map preparation for %s", lecture_id)


def _queue_summary_and_notes(lecture_id: str, owner_user_id: int) -> None:
    if os.getenv("PREGENERATE_STUDY_MATERIAL", "1").strip() != "1":
        return
    for job_type in ("summary", "detailed_notes"):
        try:
            _queue_job_for_lecture(lecture_id, owner_user_id, job_type)
        except Exception:
            LOGGER.exception("Could not queue background %s generation for lecture %s", job_type, lecture_id)


def _generation_job_progress(job_id: str):
    from storage.generation_jobs import update_generation_job

    def update(stage: str, progress: int) -> None:
        update_generation_job(job_id, stage=stage, progress=progress)

    return update


def _run_generation_job(job: dict) -> None:
    """Execute a persisted generation task and resume completed map/reduce sections."""
    from storage.generation_jobs import (
        complete_generation_job,
        delete_generation_checkpoints,
        defer_generation_job,
        fail_generation_job,
        get_generation_checkpoint,
        save_generation_checkpoint,
        update_generation_job,
    )

    job_id = job["job_id"]
    lecture_id = str(job["lecture_id"])
    owner_user_id = int(job["owner_user_id"])
    job_type = str(job["job_type"])
    request = job.get("request") or {}
    model_config = _generation_model_config(job_type)
    LOGGER.info(
        "Generation job %s routed to provider=%s task=%s model=%s reasoning=%s",
        job_id,
        model_config.get("provider", "groq"),
        model_config["task"],
        model_config["model"],
        model_config["reasoning_effort"],
    )
    progress = _generation_job_progress(job_id)
    checkpoint_get = lambda key: get_generation_checkpoint(job_id, key)
    checkpoint_set = lambda key, value: save_generation_checkpoint(job_id, key, value)
    partial_output = _generation_job_partial(job_id)
    partial_output.reset()

    try:
        from core.vector_store import get_lecture
        lecture = get_lecture(lecture_id)
        if not lecture:
            raise RuntimeError("This lecture is no longer available. It may have been deleted.")

        update_generation_job(job_id, stage="Loading lecture content", progress=5)
        runtime = get_runtime(lecture_id)
        docs = runtime["docs"]
        if not docs:
            raise RuntimeError("No indexed lecture content is available for generation.")

        if job_type == "lecture_map":
            update_generation_job(job_id, stage="Building the shared lecture evidence map", progress=15)
            shared_map = _get_shared_lecture_map(
                lecture_id, docs, runtime, owner_user_id, on_progress=progress
            )
            result = {"prepared": bool(shared_map)}
            if not shared_map:
                LOGGER.info(
                    "Shared evidence map was not built for lecture %s; Summary and Notes will read the complete lecture or use the bounded fallback pipeline",
                    lecture_id,
                )
        elif job_type == "summary":
            from features.summarizer import summarize
            update_generation_job(job_id, stage="Preparing the lecture summary", progress=15)
            source_map = _get_shared_lecture_map(
                lecture_id, docs, runtime, owner_user_id, on_progress=progress
            )
            partial_output.reset()
            content = get_or_generate_content(
                lecture_id, "summary", docs,
                lambda source_docs: summarize(
                    source_docs,
                    on_progress=progress,
                    checkpoint_get=checkpoint_get,
                    checkpoint_set=checkpoint_set,
                    dense_retriever=runtime.get("dense"),
                    bm25_retriever=runtime.get("bm25"),
                    source_map=source_map,
                    on_partial=partial_output,
                ),
                refresh=bool(request.get("refresh")),
                before_generate=lambda: enforce_model_request_limit(owner_user_id),
            )
            partial_output.flush()
            history_saved = _persist_user_study_material(
                {"id": owner_user_id}, lecture_id, lecture, docs, "summary", content
            )
            result = {"summary": content, "history_saved": history_saved}
        elif job_type == "detailed_notes":
            from features.detailed_notes import generate_detailed_notes
            update_generation_job(job_id, stage="Preparing detailed lecture notes", progress=15)
            source_map = _get_shared_lecture_map(
                lecture_id, docs, runtime, owner_user_id, on_progress=progress
            )
            partial_output.reset()
            content = get_or_generate_content(
                lecture_id, "detailed_notes", docs,
                lambda source_docs: generate_detailed_notes(
                    source_docs,
                    on_progress=progress,
                    checkpoint_get=checkpoint_get,
                    checkpoint_set=checkpoint_set,
                    dense_retriever=runtime.get("dense"),
                    bm25_retriever=runtime.get("bm25"),
                    source_map=source_map,
                    on_partial=partial_output,
                ),
                refresh=bool(request.get("refresh")),
                before_generate=lambda: enforce_model_request_limit(owner_user_id),
            )
            partial_output.flush()
            history_saved = _persist_user_study_material(
                {"id": owner_user_id}, lecture_id, lecture, docs, "detailed_notes", content
            )
            result = {"detailed_notes": content, "history_saved": history_saved}
        elif job_type.startswith("quiz_"):
            from features.quiz_generator import generate_quiz
            question_count = int(request.get("num_questions", 5))
            content_kind = f"quiz_{question_count}"
            update_generation_job(job_id, stage="Preparing lecture-based quiz", progress=15)
            serialized = get_or_generate_content(
                lecture_id,
                content_kind,
                docs,
                lambda source_docs: json.dumps(
                    generate_quiz(source_docs, num_questions=question_count, on_progress=progress),
                    ensure_ascii=False,
                ),
                refresh=bool(request.get("refresh")),
                before_generate=lambda: enforce_model_request_limit(owner_user_id),
            )
            questions = json.loads(serialized)
            if not questions:
                raise RuntimeError("The AI returned no valid quiz questions. Please try generating the quiz again.")
            from storage.generated_content import documents_fingerprint
            source_hash = documents_fingerprint(docs)
            session, _created = activity_store.create_or_get_quiz_session(
                str(job_id), owner_user_id, lecture_id, questions,
                source_hash=source_hash, refresh=bool(request.get("refresh")),
            )
            saved_session = activity_store.get_quiz_session(
                str(session["id"]), owner_user_id, lecture_id
            ) or {}
            saved_questions = saved_session.get("questions") or questions
            safe_questions = [
                {key: value for key, value in question.items() if key not in {"answer", "explanation"}}
                for question in saved_questions if isinstance(question, dict)
            ]
            result = {"questions": safe_questions, "quiz_id": str(session["id"])}
        else:
            raise RuntimeError("Unknown generation job type.")

        progress("Saving generated content", 98)
        complete_generation_job(job_id, result)
        delete_generation_checkpoints(job_id)
        if job_type == "lecture_map":
            _queue_summary_and_notes(lecture_id, owner_user_id)
    except Exception as exc:
        status = _exception_status_code(exc)
        name = exc.__class__.__name__.lower()
        retryable = (
            status in {408, 409, 425, 429, 500, 502, 503, 504}
            or isinstance(exc, (TimeoutError, ConnectionError))
            or any(part in name for part in ("timeout", "connection", "temporarilyunavailable"))
            or exc.__class__.__name__ == "GenerationQueueBusy"
        ) and exc.__class__.__name__ not in {"TokenBudgetError", "RequestBudgetError"}
        if exc.__class__.__name__ == "GenerationQueueBusy":
            LOGGER.info("Generation job %s deferred while waiting for provider capacity: %s", job_id, friendly_error(exc))
            defer_generation_job(job_id, reason=friendly_error(exc), retry_delay=15)
            return

        delay = min(20 * max(1, int(job.get("attempts") or 1)), 120)
        LOGGER.exception("Generation job %s failed", job_id)
        fail_generation_job(job_id, error=friendly_error(exc), retryable=retryable, retry_delay=delay)


def _generation_worker_loop(stop_event: threading.Event) -> None:
    """Poll the durable queue; expired leases make abandoned jobs recoverable."""
    from storage.generation_jobs import (
        claim_next_generation_job,
        heartbeat_generation_job,
    )

    while not stop_event.is_set():
        try:
            job = claim_next_generation_job(
                lease_seconds=GENERATION_JOB_LEASE_SECONDS,
                max_running=GENERATION_MAX_CONCURRENT_JOBS,
            )
            if not job:
                stop_event.wait(GENERATION_JOB_POLL_SECONDS)
                continue

            heartbeat_stop = threading.Event()

            def heartbeat() -> None:
                interval = max(10, GENERATION_JOB_LEASE_SECONDS // 3)
                while not heartbeat_stop.wait(interval):
                    try:
                        heartbeat_generation_job(
                            job["job_id"], lease_seconds=GENERATION_JOB_LEASE_SECONDS
                        )
                    except Exception:
                        LOGGER.exception("Could not renew generation job lease %s", job["job_id"])

            heartbeat_thread = threading.Thread(target=heartbeat, name=f"job-heartbeat-{job['job_id'][:8]}", daemon=True)
            heartbeat_thread.start()
            try:
                _run_generation_job(job)
            finally:
                heartbeat_stop.set()
                heartbeat_thread.join(timeout=2)
        except Exception:
            LOGGER.exception("Generation queue worker encountered an error")
            stop_event.wait(min(5.0, GENERATION_JOB_POLL_SECONDS * 2))


def get_runtime(lecture_id: str) -> dict:
    """Load a saved lecture's retrievers on first use (same as open_lecture in app.py)."""
    with RUNTIME_LOCK:
        rt = RUNTIME.get(lecture_id)
        if rt:
            RUNTIME.move_to_end(lecture_id)
            return rt
    from core.vector_store import get_lecture, load_vector_store, get_all_docs_from_store, get_dense_retriever
    from core.bm25_index import build_bm25_retriever

    lecture = get_lecture(lecture_id)
    if not lecture:
        raise HTTPException(404, "Lecture not found")
    with LOAD_LOCK:
        with RUNTIME_LOCK:
            rt = RUNTIME.get(lecture_id)
            if rt:
                RUNTIME.move_to_end(lecture_id)
                return rt
        try:
            vs = load_vector_store(
                lecture["collection_name"],
                owner_user_id=lecture.get("owner_user_id"),
            )
            docs = get_all_docs_from_store(vs)
            if not docs:
                raise RuntimeError("The saved index for this lecture is empty or missing.")
            rt = {"docs": docs, "dense": get_dense_retriever(vs, k=10), "bm25": build_bm25_retriever(docs, k=10)}
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(500, f"Couldn't open this lecture. {friendly_error(e)}")
        cache_runtime(lecture_id, rt)
    return rt


def get_engine(lecture_id: str, session_id: str, user_id: int):
    """Return a chat engine isolated to one authenticated, durable conversation."""
    key = (str(lecture_id), int(user_id), session_id)
    with ENGINE_LOCK:
        eng = ENGINES.get(key)
        if eng is not None:
            return eng

    # Loading a runtime may evict other engines. Do it without ENGINE_LOCK so
    # another request cannot deadlock while waiting for the runtime load lock.
    rt = get_runtime(lecture_id)
    from core.rag_engine import RAGEngine
    with ENGINE_LOCK:
        eng = ENGINES.get(key)
        if eng is None:
            eng = RAGEngine(rt["dense"], rt["bm25"])
            # Restore the last memory window from the authenticated user's own
            # saved conversation. Persistence errors must not break RAG chat.
            try:
                for turn in study_history_store.list_chat_turns(
                    int(user_id), str(lecture_id), str(session_id), limit=5
                ):
                    eng.memory.add_user_message(turn["question"])
                    eng.memory.add_ai_message(turn["answer"])
            except Exception:
                LOGGER.exception("Could not restore saved chat memory for lecture %s", lecture_id)
            if len(ENGINES) >= MAX_ENGINES:
                ENGINES.pop(next(iter(ENGINES)))
            ENGINES[key] = eng
        return eng


# ── Processing pipeline (process_uploaded_file from app.py, minus Streamlit) ─
STEPS = ["Extracting audio", "Transcribing lecture", "Chunking transcript",
         "Building search index", "Warming up reranker", "Saving to library"]


def set_step(job: dict, i: int):
    job["step"], job["stage"] = i + 1, STEPS[i]


def finish_job(job_id: str, **updates) -> None:
    """Publish a terminal job state atomically for pollers and queue accounting."""
    with JOB_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.update(updates)
            job["finished_at"] = time.time()


def run_job(
    job_id: str,
    source: str,
    is_url: bool,
    owner_user_id: int,
    reference_files: list[dict] | None = None,
    display_title: str | None = None,
):
    job = JOBS[job_id]
    reference_files = reference_files or []
    job.setdefault("warnings", [])
    audio_path = None
    vector_store = None
    lecture_id = None
    job["status"] = "queued"
    try:
        with PROCESS_LOCK:
            job["status"] = "running"

            video_title = None
            transcript_path = None
            set_step(job, 0)

            # Captions are far cheaper than speech recognition for multi-hour YouTube videos.
            # If English captions are unavailable, continue with the normal audio pipeline.
            if is_url:
                job["stage"] = "Checking for YouTube captions"
                try:
                    from utils.audio_processor import download_youtube_captions
                    caption_result = download_youtube_captions(source)
                except Exception as e:
                    print(f"[job {job_id}] caption-first processing skipped: {friendly_error(e)}")
                    caption_result = None

                if caption_result:
                    from utils.transcriber import save_transcript
                    segments, video_title = caption_result
                    safe_title = re.sub(r"[^A-Za-z0-9._-]+", "_", video_title).strip("._")[:150] or "YouTube_lecture"
                    transcript_path = save_transcript(segments, os.path.join("audio_files", safe_title + ".mp3"))
                    del segments
                    gc.collect()
                    job["step"] = 2
                    job["stage"] = "YouTube captions ready"

            if transcript_path is None:
                if is_url and not YOUTUBE_ENABLED:
                    raise RuntimeError(
                        "No usable English YouTube captions were available. This server has YouTube audio downloading disabled. "
                        "Try a video with English captions or run the project locally with YOUTUBE_ENABLED=1."
                    )
                set_step(job, 0)
                from utils.audio_processor import get_audio_path
                audio_path = get_audio_path(source)
                if not audio_path or not os.path.exists(audio_path):
                    raise RuntimeError("No audio could be extracted from this source.")
                size = os.path.getsize(audio_path)
                print(f"[job {job_id}] audio file: {audio_path} ({size / 1024:.0f} KB)")
                if size < 2048:
                    raise RuntimeError(
                        f"The audio file is nearly empty ({size} bytes). YouTube probably "
                        "cut the download. Try again, try another video, or upload the file."
                    )

                set_step(job, 1)
                from utils.transcriber import transcribe_with_timestamps, save_transcript
                def transcription_progress(message: str):
                    job["stage"] = message
                segments = transcribe_with_timestamps(audio_path, progress_callback=transcription_progress)
                if not segments:
                    raise RuntimeError("The transcription came back empty. The recording may be silent.")
                transcript_path = save_transcript(segments, audio_path)
                del segments
                gc.collect()

            set_step(job, 2)
            from core.chunker import chunk_from_file
            docs = chunk_from_file(transcript_path, method="semantic")
            if not docs:
                raise RuntimeError("No text chunks could be created from the transcript.")
            job["chunks_created"] = len(docs)
            job["stage"] = f"Created {len(docs)} transcript chunks"
            LOGGER.info("[job %s] transcript chunking created %s chunks", job_id, len(docs))
            for doc in docs:
                doc.metadata["source_type"] = "lecture_transcript"

            # Lecturer-provided material is optional. A malformed attachment should
            # not prevent a valid lecture recording from being processed.
            if reference_files:
                from core.chunker import chunk_text
                for index, item in enumerate(reference_files, start=1):
                    try:
                        job["stage"] = f"Reading lecturer material {index} of {len(reference_files)}"
                        text = extract_reference_text(item["path"], item["filename"])
                        if not text.strip():
                            raise ValueError("No readable text was found in this file.")
                        if len(text) > MAX_REFERENCE_TEXT_CHARS:
                            text = text[:MAX_REFERENCE_TEXT_CHARS]
                            job["warnings"].append(
                                f"{item['filename']}: only the first {MAX_REFERENCE_TEXT_CHARS:,} characters were indexed."
                            )
                        material_docs = chunk_text(text, source=item["filename"], method="fixed")
                        for chunk_index, doc in enumerate(material_docs):
                            doc.metadata.update({
                                "source_type": "lecturer_material",
                                "filename": item["filename"],
                                "document_chunk": chunk_index,
                            })
                        docs.extend(material_docs)
                    except Exception as e:
                        warning = f"Could not read {item['filename']}: {friendly_error(e)}"
                        job["warnings"].append(warning)
                        print(f"[job {job_id}] {warning}")

            set_step(job, 3)
            from core.vector_store import (build_vector_store, get_dense_retriever,
                                           new_collection_name, register_lecture)
            from core.bm25_index import build_bm25_retriever
            collection = new_collection_name()
            vector_store = build_vector_store(
                docs,
                reset=True,
                collection_name=collection,
                owner_user_id=owner_user_id,
            )
            dense = get_dense_retriever(vector_store, k=10)
            bm25 = build_bm25_retriever(docs, k=10)

            set_step(job, 4)
            import core.reranker  # noqa: F401  (import loads the model)

            set_step(job, 5)
            fallback_source = audio_path or source
            title = video_title or display_title or os.path.splitext(os.path.basename(fallback_source))[0]
            lecture_id = register_lecture(title=title, collection_name=collection,
                                          num_chunks=len(docs), transcript_path=transcript_path,
                                          owner_user_id=owner_user_id)
            cache_runtime(lecture_id, {"docs": docs, "dense": dense, "bm25": bm25})

        finish_job(job_id, status="done", lecture_id=lecture_id, stage="Workspace ready")
        _queue_lecture_map_preparation(lecture_id, owner_user_id)
    except Exception as e:
        if lecture_id is None and vector_store is not None:
            try:
                vector_store.delete_collection()
            except Exception:
                pass
        finish_job(
            job_id,
            status="error",
            error=f"Processing failed during {job.get('stage', 'startup')}. {friendly_error(e)}",
        )
    finally:
        paths_to_remove = {source if not is_url else None, audio_path}
        paths_to_remove.update(item.get("path") for item in reference_files)
        for p in paths_to_remove:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def run_document_job(job_id: str, uploaded_files: list[dict], owner_user_id: int):
    """Build a searchable study workspace directly from uploaded documents."""
    job = JOBS[job_id]
    job.update(status="queued", step=0, total=4, stage="Waiting to start")
    vector_store = None
    lecture_id = None
    collection_name = None
    uploaded_files = uploaded_files or []

    try:
        with PROCESS_LOCK:
            job.update(status="running", step=1, stage="Extracting documents")
            from core.chunker import chunk_text

            all_docs = []
            indexed_filenames = []
            batch_id = uuid.uuid4().hex[:12]

            for index, item in enumerate(uploaded_files, start=1):
                filename = item["filename"]
                try:
                    job.update(
                        step=1,
                        stage=f"Extracting document {index} of {len(uploaded_files)}: {filename}",
                    )
                    text = extract_reference_text(item["path"], filename)
                    if len(text) > MAX_DOCUMENT_TEXT_CHARS:
                        text = text[:MAX_DOCUMENT_TEXT_CHARS]
                        job["warnings"].append(
                            f"{filename}: only the first {MAX_DOCUMENT_TEXT_CHARS:,} characters were indexed."
                        )

                    job.update(
                        step=2,
                        stage=f"Cleaning and chunking document {index} of {len(uploaded_files)}",
                    )
                    chunks = chunk_text(text, source=filename, method="fixed")
                    if not chunks:
                        raise RuntimeError("No searchable chunks were created.")

                    document_id = uuid.uuid4().hex[:12]
                    extension = os.path.splitext(filename)[1].lower().lstrip(".")
                    for chunk_index, doc in enumerate(chunks):
                        doc.metadata.update({
                            "source_type": "uploaded_document",
                            "filename": filename,
                            "document_type": extension,
                            "document_id": document_id,
                            "document_chunk": chunk_index,
                            "ingestion_batch_id": batch_id,
                        })
                    all_docs.extend(chunks)
                    indexed_filenames.append(filename)
                except Exception as exc:
                    warning = f"Could not index {filename}: {friendly_error(exc)}"
                    job["warnings"].append(warning)
                    print(f"[job {job_id}] {warning}")

            if not all_docs:
                details = " ".join(job.get("warnings", []))
                raise RuntimeError(
                    "No documents could be indexed. " + details
                    if details else "No readable document content was found."
                )

            job.update(step=3, stage="Building the searchable document index")
            from core.vector_store import (
                build_vector_store,
                delete_collection,
                get_dense_retriever,
                new_collection_name,
                register_lecture,
            )
            from core.bm25_index import build_bm25_retriever

            collection_name = new_collection_name()
            vector_store = build_vector_store(
                all_docs,
                reset=True,
                collection_name=collection_name,
                owner_user_id=owner_user_id,
            )
            dense = get_dense_retriever(vector_store, k=10)
            bm25 = build_bm25_retriever(all_docs, k=10)

            job.update(step=4, stage="Saving the document study workspace")
            stems = [os.path.splitext(name)[0] for name in indexed_filenames]
            if len(stems) == 1:
                title = stems[0]
            else:
                preview = ", ".join(stems[:2])
                suffix = f" + {len(stems) - 2} more" if len(stems) > 2 else ""
                title = f"{len(stems)} documents: {preview}{suffix}"
            title = title[:200] or "Uploaded documents"

            lecture_id = register_lecture(
                title=title,
                collection_name=collection_name,
                num_chunks=len(all_docs),
                transcript_path=None,
                owner_user_id=owner_user_id,
                content_type="documents",
                source_files=indexed_filenames,
            )
            cache_runtime(lecture_id, {
                "docs": all_docs,
                "dense": dense,
                "bm25": bm25,
            })

        finish_job(
            job_id,
            status="done",
            lecture_id=lecture_id,
            stage="Document workspace ready",
            indexed_files=indexed_filenames,
            num_chunks=len(all_docs),
        )
        _queue_lecture_map_preparation(lecture_id, owner_user_id)
    except Exception as exc:
        if collection_name and lecture_id is None:
            try:
                if vector_store is not None:
                    vector_store.delete_collection()
                else:
                    delete_collection(collection_name, owner_user_id=owner_user_id)
            except Exception:
                pass
            with RUNTIME_LOCK:
                RUNTIME.pop(collection_name, None)
        finish_job(
            job_id,
            status="error",
            error=f"Document processing failed during {job.get('stage', 'startup')}. {friendly_error(exc)}",
        )
    finally:
        for item in uploaded_files:
            path = item.get("path")
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass


def _prune_jobs_locked(now: float) -> None:
    """Remove expired completed jobs and keep the in-memory job registry bounded."""
    terminal = {"done", "error"}
    for job_id, job in list(JOBS.items()):
        if job.get("status") not in terminal:
            continue
        finished = float(job.get("finished_at", job.get("created_at", now)))
        if now - finished >= JOB_RETENTION_SECONDS:
            JOBS.pop(job_id, None)

    if len(JOBS) >= MAX_RETAINED_JOBS:
        completed = sorted(
            (
                (float(job.get("finished_at", job.get("created_at", now))), job_id)
                for job_id, job in JOBS.items()
                if job.get("status") in terminal
            ),
            key=lambda item: item[0],
        )
        while len(JOBS) >= MAX_RETAINED_JOBS and completed:
            _, old_job_id = completed.pop(0)
            JOBS.pop(old_job_id, None)


def new_job(owner_user_id: int | None = None) -> str:
    now = time.time()
    with JOB_LOCK:
        _prune_jobs_locked(now)
        active_jobs = [
            job for job in JOBS.values()
            if job.get("status") in {"queued", "running"}
        ]
        if len(active_jobs) >= MAX_ACTIVE_JOBS_TOTAL:
            raise HTTPException(429, "The processing queue is full. Wait for a current job to finish and try again.")
        if owner_user_id is not None:
            user_active = sum(
                1 for job in active_jobs
                if job.get("owner_user_id") == owner_user_id
            )
            if user_active >= MAX_ACTIVE_JOBS_PER_USER:
                raise HTTPException(429, "You already have the maximum number of active processing jobs. Wait for one to finish.")
        if len(JOBS) >= MAX_RETAINED_JOBS:
            raise HTTPException(503, "The job registry is temporarily full. Try again after existing jobs finish.")

        job_id = uuid.uuid4().hex[:12]
        JOBS[job_id] = {
            "status": "queued",
            "stage": "Waiting to start",
            "step": 0,
            "total": len(STEPS),
            "lecture_id": None,
            "error": None,
            "warnings": [],
            "owner_user_id": owner_user_id,
            "created_at": now,
        }
        return job_id


def _remove_temporary_uploads(items: list[dict] | None) -> None:
    for item in items or []:
        path = item.get("path")
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


def start_document_job(uploaded_files: list[dict], owner_user_id: int):
    try:
        job_id = new_job(owner_user_id)
    except Exception:
        _remove_temporary_uploads(uploaded_files)
        raise
    with JOB_LOCK:
        JOBS[job_id]["total"] = 4
    thread = threading.Thread(
        target=run_document_job,
        args=(job_id, uploaded_files, owner_user_id),
        daemon=True,
    )
    try:
        thread.start()
    except Exception:
        with JOB_LOCK:
            JOBS.pop(job_id, None)
        _remove_temporary_uploads(uploaded_files)
        raise
    return job_id, thread


def start_job(
    source: str,
    is_url: bool,
    owner_user_id: int,
    reference_files: list[dict] | None = None,
    display_title: str | None = None,
):
    try:
        job_id = new_job(owner_user_id)
    except Exception:
        _remove_temporary_uploads(reference_files)
        if not is_url and source and os.path.exists(source):
            try:
                os.remove(source)
            except OSError:
                pass
        raise
    thread = threading.Thread(
        target=run_job,
        args=(job_id, source, is_url, owner_user_id, reference_files, display_title),
        daemon=True,
    )
    try:
        thread.start()
    except Exception:
        with JOB_LOCK:
            JOBS.pop(job_id, None)
        _remove_temporary_uploads(reference_files)
        if not is_url and source and os.path.exists(source):
            try:
                os.remove(source)
            except OSError:
                pass
        raise
    return job_id, thread


def uploaded_lecture_title(filename: str | None) -> str:
    """Return a safe display title from the original uploaded filename."""
    supplied = (filename or "").replace("\\", "/")
    basename = os.path.basename(supplied)
    title = os.path.splitext(basename)[0].strip()
    return title or "Uploaded lecture"


def job_events(job_id: str, thread: threading.Thread):
    """
    Streams progress as newline-delimited JSON for as long as the job runs.
    The work happens inside this open request on purpose: Cloud Run only gives
    the container CPU while a request is being served.
    """
    last, last_beat = None, time.time()
    while True:
        with JOB_LOCK:
            job = dict(JOBS[job_id])
        alive = thread.is_alive()
        if not alive and job.get("status") not in {"done", "error"}:
            with JOB_LOCK:
                current = JOBS.get(job_id)
                if current and current.get("status") not in {"done", "error"}:
                    current.update(
                        status="error",
                        error="Processing stopped unexpectedly. Please retry the upload.",
                        finished_at=time.time(),
                    )
                job = dict(JOBS.get(job_id) or job)
        snap = {k: job.get(k) for k in ("status", "stage", "step", "total", "lecture_id", "error", "warnings")}
        if snap != last:
            yield json.dumps(snap) + "\n"
            last, last_beat = snap, time.time()
        elif time.time() - last_beat > 10:
            yield "\n"  # heartbeat so proxies keep the connection open
            last_beat = time.time()
        if job.get("status") in ("done", "error"):
            break
        time.sleep(1)


# ── Routes: health + processing ──────────────────────────────────────────────
class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["student", "faculty"] = "student"
    classroom_code: str | None = Field(default=None, max_length=32)


class ClassroomCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=100)
    department: str = Field(default="", max_length=100)
    semester: str = Field(default="", max_length=30)
    academic_year: str = Field(default="", max_length=30)


class ClassroomJoinRequest(BaseModel):
    code: str = Field(min_length=8, max_length=32)


class ClassroomInviteRequest(BaseModel):
    expires_in_days: int = Field(default=30, ge=1, le=365)
    max_uses: int | None = Field(default=100, ge=1, le=5000)


class ClassroomResourceCreateRequest(BaseModel):
    lecture_id: str = Field(min_length=1, max_length=128)


class ClassroomAnnouncementRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=5000)
    is_pinned: bool = False


class StudentActivityEventRequest(BaseModel):
    lecture_id: str = Field(min_length=1, max_length=128)
    event_type: Literal["lecture_opened", "summary_accessed", "detailed_notes_accessed"]
    event_key: str | None = Field(default=None, max_length=120)


class QuizAttemptSubmitRequest(BaseModel):
    quiz_id: str = Field(min_length=1, max_length=64)
    submission_id: str = Field(min_length=8, max_length=100)
    answers: list[str | None] = Field(min_length=1, max_length=10)


class ClassroomDoubtCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=5000)
    lecture_id: str | None = Field(default=None, max_length=128)


class ClassroomDoubtResponseRequest(BaseModel):
    response: str = Field(min_length=1, max_length=5000)
    status: Literal["answered", "resolved"] = "answered"


class QuestionPaperGenerateRequest(BaseModel):
    lecture_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="Question Paper", min_length=1, max_length=160)
    difficulty: Literal["mixed", "easy", "medium", "hard"] = "mixed"
    question_type: Literal["mixed", "mcq", "short_answer", "long_answer"] = "mixed"
    num_questions: int = Field(default=5, ge=1, le=12)
    marks_per_question: int = Field(default=2, ge=1, le=20)


class FacultyInterventionUpdateRequest(BaseModel):
    status: Literal["open", "in_progress", "resolved", "dismissed"]
    faculty_note: str = Field(default="", max_length=2000)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class DisplayNameUpdateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=100)

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned


@app.post("/api/auth/register")
def register(req: RegisterRequest, response: Response, request: Request):
    client = request.client.host if request.client else "unknown"
    if not allow_auth_attempt(client):
        raise HTTPException(429, "Too many authentication attempts. Try again in a few minutes.")
    classroom_code = (req.classroom_code or "").strip()
    if classroom_code and req.role != "student":
        raise HTTPException(400, "Only student accounts can use a classroom invitation code.")
    if classroom_code:
        try:
            classroom_store.validate_invite_code(classroom_code)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    try:
        user = auth_store.create_user(req.email, req.display_name, req.password, req.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    enrollment = None
    if classroom_code:
        try:
            enrollment = classroom_store.join_classroom_by_code(user["id"], classroom_code)
        except ValueError as exc:
            # Do not leave a half-registered account if the invite becomes invalid
            # between pre-validation and enrollment (e.g. max-uses race).
            auth_store.delete_user(user["id"])
            raise HTTPException(400, str(exc))

    token, csrf_token = auth_store.create_session(user["id"])
    set_session_cookie(response, token)
    return {"user": user, "csrf_token": csrf_token, "classroom": enrollment}


@app.post("/api/auth/login")
def login(req: LoginRequest, response: Response, request: Request):
    client = request.client.host if request.client else "unknown"
    if not allow_auth_attempt(client):
        raise HTTPException(429, "Too many login attempts. Try again in a few minutes.")
    user = auth_store.authenticate_user(req.email, req.password)
    if not user:
        raise HTTPException(401, "Email or password is incorrect, or the account is disabled.")
    clear_auth_attempts(client)
    token, csrf_token = auth_store.create_session(user["id"])
    set_session_cookie(response, token)
    return {"user": user, "csrf_token": csrf_token}


@app.get("/api/auth/me")
def me(request: Request, user: dict = Depends(current_user)):
    session = auth_store.get_session(request.cookies.get(SESSION_COOKIE))
    return {"user": user, "csrf_token": session["csrf_token"]}


@app.patch("/api/auth/profile")
def update_profile(req: DisplayNameUpdateRequest, user: dict = Depends(current_user)):
    """Allow any active account to edit its own display name only."""
    try:
        updated = auth_store.update_display_name(user["id"], req.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if updated is None:
        raise HTTPException(status_code=404, detail="Account was not found or is inactive.")
    return {"user": updated}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, user: dict = Depends(current_user)):
    auth_store.revoke_session(request.cookies.get(SESSION_COOKIE))
    clear_session_cookie(response)
    return {"logged_out": True}


@app.get("/api/classrooms")
def list_classrooms(user: dict = Depends(current_user)):
    if user["role"] == "faculty":
        return classroom_store.list_faculty_classrooms(user["id"])
    if user["role"] == "student":
        return classroom_store.list_student_classrooms(user["id"])
    raise HTTPException(403, "Only students and faculty can access classrooms.")


@app.post("/api/classrooms/join")
def join_classroom(req: ClassroomJoinRequest, user: dict = Depends(require_roles("student"))):
    try:
        return classroom_store.join_classroom_by_code(user["id"], req.code)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/faculty/classrooms")
def create_classroom(req: ClassroomCreateRequest, user: dict = Depends(require_roles("faculty"))):
    try:
        return classroom_store.create_classroom(user["id"], req.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/faculty/classrooms/{classroom_id}")
def faculty_classroom_detail(classroom_id: str, user: dict = Depends(require_roles("faculty"))):
    classroom = classroom_store.get_faculty_classroom_detail(classroom_id, user["id"])
    if not classroom:
        raise HTTPException(404, "Classroom not found")
    classroom["resources"] = _live_classroom_resources(
        classroom_content_store.list_faculty_resources(classroom_id, user["id"])
    )
    classroom["announcements"] = classroom_content_store.list_faculty_announcements(
        classroom_id, user["id"]
    )
    return classroom


@app.post("/api/faculty/classrooms/{classroom_id}/invites")
def create_classroom_invite(
    classroom_id: str, req: ClassroomInviteRequest, user: dict = Depends(require_roles("faculty"))
):
    try:
        invite = classroom_store.create_invite(
            classroom_id, user["id"], req.expires_in_days, req.max_uses
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not invite:
        raise HTTPException(404, "Classroom not found")
    return invite


@app.delete("/api/faculty/classrooms/{classroom_id}/invites/{invite_id}")
def revoke_classroom_invite(
    classroom_id: str, invite_id: str, user: dict = Depends(require_roles("faculty"))
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    if not classroom_store.revoke_invite(classroom_id, invite_id, user["id"]):
        raise HTTPException(404, "Invitation not found or already revoked")
    return {"revoked": True, "invite_id": invite_id}


@app.delete("/api/faculty/classrooms/{classroom_id}/students/{student_user_id}")
def remove_classroom_student(
    classroom_id: str, student_user_id: int, user: dict = Depends(require_roles("faculty"))
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    if not classroom_store.remove_student(classroom_id, student_user_id, user["id"]):
        raise HTTPException(404, "Student is not enrolled in this classroom")
    return {"removed": True, "student_user_id": student_user_id}


def _live_classroom_resources(resources: list[dict]) -> list[dict]:
    """Filter stale shared-resource rows against the existing lecture registry."""
    if not resources:
        return []
    from core.vector_store import get_lecture
    live = []
    for resource in resources:
        lecture = get_lecture(str(resource.get("lecture_id") or ""))
        if not lecture:
            continue
        try:
            if int(lecture.get("owner_user_id")) != int(resource.get("faculty_user_id")):
                continue
        except (TypeError, ValueError):
            continue
        item = dict(resource)
        display_lecture = with_title(lecture)
        item.update({
            "lecture_title": display_lecture.get("title") or item.get("lecture_title") or "Shared lecture",
            "content_type": lecture.get("content_type") or item.get("content_type") or "lecture",
            "num_chunks": int(lecture.get("num_chunks") or 0),
        })
        live.append(item)
    return live


@app.post("/api/faculty/classrooms/{classroom_id}/resources")
def share_classroom_resource(
    classroom_id: str,
    req: ClassroomResourceCreateRequest,
    user: dict = Depends(require_roles("faculty")),
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    lecture = require_owned_lecture_access(req.lecture_id, user)
    try:
        resource = classroom_content_store.add_classroom_resource(classroom_id, user["id"], lecture)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return resource


@app.delete("/api/faculty/classrooms/{classroom_id}/resources/{resource_id}")
def unshare_classroom_resource(
    classroom_id: str,
    resource_id: str,
    user: dict = Depends(require_roles("faculty")),
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    if not classroom_content_store.remove_classroom_resource(classroom_id, resource_id, user["id"]):
        raise HTTPException(404, "Shared resource not found")
    return {"unshared": True, "resource_id": resource_id}


@app.post("/api/faculty/classrooms/{classroom_id}/announcements")
def post_classroom_announcement(
    classroom_id: str,
    req: ClassroomAnnouncementRequest,
    user: dict = Depends(require_roles("faculty")),
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    try:
        return classroom_content_store.create_announcement(
            classroom_id, user["id"], req.title, req.body, req.is_pinned
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.patch("/api/faculty/classrooms/{classroom_id}/announcements/{announcement_id}")
def edit_classroom_announcement(
    classroom_id: str,
    announcement_id: str,
    req: ClassroomAnnouncementRequest,
    user: dict = Depends(require_roles("faculty")),
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    try:
        announcement = classroom_content_store.update_announcement(
            classroom_id, announcement_id, user["id"], req.title, req.body, req.is_pinned
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not announcement:
        raise HTTPException(404, "Announcement not found")
    return announcement


@app.delete("/api/faculty/classrooms/{classroom_id}/announcements/{announcement_id}")
def delete_classroom_announcement(
    classroom_id: str,
    announcement_id: str,
    user: dict = Depends(require_roles("faculty")),
):
    if not classroom_store.get_faculty_classroom(classroom_id, user["id"]):
        raise HTTPException(404, "Classroom not found")
    if not classroom_content_store.delete_announcement(classroom_id, announcement_id, user["id"]):
        raise HTTPException(404, "Announcement not found")
    return {"deleted": True, "announcement_id": announcement_id}


@app.get("/api/classrooms/{classroom_id}")
def student_classroom_detail(
    classroom_id: str, user: dict = Depends(require_roles("student"))
):
    classroom = next(
        (item for item in classroom_store.list_student_classrooms(user["id"])
         if str(item.get("id")) == str(classroom_id)),
        None,
    )
    if not classroom:
        raise HTTPException(404, "Classroom not found")
    resources = classroom_content_store.list_student_classroom_resources(user["id"], classroom_id)
    announcements = classroom_content_store.list_student_announcements(user["id"], classroom_id)
    if resources is None or announcements is None:
        raise HTTPException(404, "Classroom not found")
    classroom["resources"] = _live_classroom_resources(resources)
    classroom["announcements"] = announcements
    return classroom


@app.post("/api/activity/events")
def record_student_activity_event(
    req: StudentActivityEventRequest, user: dict = Depends(require_roles("student"))
):
    lecture = require_lecture_access(req.lecture_id, user)
    inserted = _record_student_activity(
        user, req.lecture_id, req.event_type,
        event_key=req.event_key, lecture=lecture,
    )
    return {"recorded": inserted > 0, "classrooms_recorded": inserted}


@app.get("/api/faculty/classrooms/{classroom_id}/analytics")
def faculty_classroom_analytics(
    classroom_id: str,
    user: dict = Depends(require_roles("faculty")),
):
    report = analytics_store.get_classroom_analytics(classroom_id, user["id"])
    if report is None:
        raise HTTPException(404, "Classroom not found")
    return report


@app.get("/api/faculty/classrooms/{classroom_id}/students/{student_user_id}/performance")
def faculty_student_performance(
    classroom_id: str,
    student_user_id: int,
    user: dict = Depends(require_roles("faculty")),
):
    report = analytics_store.get_student_performance(
        classroom_id, student_user_id, user["id"]
    )
    if report is None:
        raise HTTPException(404, "Student or classroom not found")
    return report


@app.get("/api/faculty/classrooms/{classroom_id}/reports/progress.csv")
def faculty_classroom_progress_report(
    classroom_id: str,
    user: dict = Depends(require_roles("faculty")),
):
    content = analytics_store.classroom_progress_csv(classroom_id, user["id"])
    if content is None:
        raise HTTPException(404, "Classroom not found")
    classroom = classroom_store.get_faculty_classroom(classroom_id, user["id"]) or {}
    filename = analytics_store.safe_filename(classroom.get("name", "classroom") + "-progress")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/faculty/classrooms/{classroom_id}/students/{student_user_id}/report.csv")
def faculty_student_progress_report(
    classroom_id: str,
    student_user_id: int,
    user: dict = Depends(require_roles("faculty")),
):
    content = analytics_store.student_progress_csv(
        classroom_id, student_user_id, user["id"]
    )
    if content is None:
        raise HTTPException(404, "Student or classroom not found")
    filename = analytics_store.safe_filename(f"student-{student_user_id}-progress")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/faculty/classrooms/{classroom_id}/activity")
def faculty_classroom_activity(
    classroom_id: str,
    event_limit: int = Query(default=100, ge=1, le=200),
    attempt_limit: int = Query(default=100, ge=1, le=200),
    user: dict = Depends(require_roles("faculty")),
):
    activity = activity_store.list_faculty_classroom_activity(
        classroom_id, user["id"], event_limit=event_limit, attempt_limit=attempt_limit
    )
    if activity is None:
        raise HTTPException(404, "Classroom not found")
    return activity


# Phase 5 – classroom academic intelligence, doubts, and faculty support.
@app.get("/api/classrooms/{classroom_id}/doubts")
def student_classroom_doubts(
    classroom_id: str, user: dict = Depends(require_roles("student")),
):
    doubts = phase5_store.list_student_doubts(classroom_id, user["id"])
    if doubts is None:
        raise HTTPException(404, "Classroom not found")
    return {"doubts": doubts}


@app.post("/api/classrooms/{classroom_id}/doubts", status_code=201)
def create_student_classroom_doubt(
    classroom_id: str, req: ClassroomDoubtCreateRequest,
    user: dict = Depends(require_roles("student")),
):
    if req.lecture_id:
        resources = classroom_content_store.list_student_classroom_resources(user["id"], classroom_id)
        if resources is None:
            raise HTTPException(404, "Classroom not found")
        if not any(str(item.get("lecture_id")) == str(req.lecture_id) for item in resources):
            raise HTTPException(400, "Choose a lecture shared with this classroom.")
    try:
        item = phase5_store.create_doubt(
            classroom_id, user["id"], req.title, req.body, req.lecture_id
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if item is None:
        raise HTTPException(404, "Classroom not found")
    return item


@app.get("/api/faculty/classrooms/{classroom_id}/doubts")
def faculty_classroom_doubts(
    classroom_id: str, status: Literal["all", "open", "answered", "resolved"] = "all",
    user: dict = Depends(require_roles("faculty")),
):
    try:
        doubts = phase5_store.list_faculty_doubts(classroom_id, user["id"], status=status)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if doubts is None:
        raise HTTPException(404, "Classroom not found")
    return {"doubts": doubts}


@app.patch("/api/faculty/classrooms/{classroom_id}/doubts/{doubt_id}")
def respond_to_classroom_doubt(
    classroom_id: str, doubt_id: str, req: ClassroomDoubtResponseRequest,
    user: dict = Depends(require_roles("faculty")),
):
    try:
        item = phase5_store.respond_to_doubt(
            classroom_id, doubt_id, user["id"], req.response, req.status
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if item is None:
        raise HTTPException(404, "Doubt or classroom not found")
    return item


@app.get("/api/faculty/classrooms/{classroom_id}/weak-topics")
def faculty_classroom_weak_topics(
    classroom_id: str, user: dict = Depends(require_roles("faculty")),
):
    report = phase5_store.get_classroom_topic_outcomes(classroom_id, user["id"])
    if report is None:
        raise HTTPException(404, "Classroom not found")
    pending = phase5_store.list_unclassified_quiz_questions(classroom_id, user["id"], limit=1)
    report["has_pending_classification"] = bool(pending)
    return report


@app.post("/api/faculty/classrooms/{classroom_id}/weak-topics/analyze")
def analyze_faculty_classroom_weak_topics(
    classroom_id: str, user: dict = Depends(require_roles("faculty")),
):
    classroom = classroom_store.get_faculty_classroom(classroom_id, user["id"])
    if not classroom:
        raise HTTPException(404, "Classroom not found")
    pending = phase5_store.list_unclassified_quiz_questions(classroom_id, user["id"], limit=6)
    if pending is None:
        raise HTTPException(404, "Classroom not found")
    classified_count = 0
    if pending:
        try:
            enforce_model_request_limit(user["id"])
            from features.weak_topic_analyzer import classify_question_topics
            classified = classify_question_topics(pending, subject=classroom.get("subject") or "")
            records = []
            # The classifier is intentionally bounded to five legacy questions per call.
            lookup = {item["key"]: item for item in pending[:5]}
            for item in classified:
                source = lookup.get(item["key"])
                if not source:
                    continue
                records.append({
                    "attempt_row_id": source["attempt_row_id"],
                    "question_index": source["question_index"],
                    "topic": item["topic"],
                    "confidence": item["confidence"],
                })
            saved = phase5_store.save_question_topic_classifications(
                classroom_id, user["id"], records
            )
            classified_count = int(saved or 0)
        except HTTPException:
            raise
        except Exception as exc:
            status = 429 if _exception_status_code(exc) == 429 or exc.__class__.__name__ in {"TokenBudgetError", "RequestBudgetError"} else 502
            raise HTTPException(status, friendly_error(exc))
    report = phase5_store.get_classroom_topic_outcomes(classroom_id, user["id"])
    if report is None:
        raise HTTPException(404, "Classroom not found")
    report["newly_classified_questions"] = classified_count
    remaining = phase5_store.list_unclassified_quiz_questions(classroom_id, user["id"], limit=1)
    report["pending_classification_batch_remaining"] = bool(remaining)
    report["has_pending_classification"] = bool(remaining)
    return report


@app.post("/api/faculty/classrooms/{classroom_id}/question-papers")
def generate_faculty_question_paper(
    classroom_id: str, req: QuestionPaperGenerateRequest,
    user: dict = Depends(require_roles("faculty")),
):
    classroom = classroom_store.get_faculty_classroom(classroom_id, user["id"])
    if not classroom:
        raise HTTPException(404, "Classroom not found")
    resources = classroom_content_store.list_faculty_resources(classroom_id, user["id"])
    resource = next((item for item in resources if str(item.get("lecture_id")) == str(req.lecture_id)), None)
    if not resource:
        raise HTTPException(404, "Select a lecture shared with this classroom")
    try:
        lecture = require_owned_lecture_access(req.lecture_id, user)
        runtime = get_runtime(req.lecture_id)
        enforce_model_request_limit(user["id"])
        from features.question_paper_generator import generate_question_paper
        generated = generate_question_paper(
            runtime["docs"], title=req.title, difficulty=req.difficulty,
            question_type=req.question_type, num_questions=req.num_questions,
            marks_per_question=req.marks_per_question,
        )
        paper = phase5_store.save_question_paper(
            classroom_id, user["id"], req.lecture_id,
            str(with_title(lecture).get("title") or resource.get("lecture_title") or "Lecture"),
            req.title, req.difficulty, req.question_type, generated["questions"],
            instructions=generated.get("instructions", ""),
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        status = 429 if _exception_status_code(exc) == 429 or exc.__class__.__name__ in {"TokenBudgetError", "RequestBudgetError"} else 502
        raise HTTPException(status, friendly_error(exc))
    if paper is None:
        raise HTTPException(404, "Classroom resource not found")
    paper["instructions"] = generated["instructions"]
    paper["questions"] = generated["questions"]
    return paper


@app.get("/api/faculty/classrooms/{classroom_id}/question-papers")
def list_faculty_question_papers(
    classroom_id: str, user: dict = Depends(require_roles("faculty")),
):
    papers = phase5_store.list_question_papers(classroom_id, user["id"])
    if papers is None:
        raise HTTPException(404, "Classroom not found")
    return {"papers": papers}


@app.get("/api/faculty/classrooms/{classroom_id}/question-papers/{paper_id}")
def faculty_question_paper_detail(
    classroom_id: str, paper_id: str, user: dict = Depends(require_roles("faculty")),
):
    paper = phase5_store.get_question_paper(classroom_id, paper_id, user["id"])
    if paper is None:
        raise HTTPException(404, "Question paper not found")
    return paper


@app.get("/api/faculty/classrooms/{classroom_id}/interventions")
def faculty_classroom_interventions(
    classroom_id: str, user: dict = Depends(require_roles("faculty")),
):
    analytics = analytics_store.get_classroom_analytics(classroom_id, user["id"])
    if analytics is None:
        raise HTTPException(404, "Classroom not found")
    topic_report = phase5_store.get_classroom_topic_outcomes(classroom_id, user["id"])
    if topic_report is None:
        raise HTTPException(404, "Classroom not found")
    suggestions = phase5_store.build_faculty_intervention_suggestions(
        classroom_id, user["id"], analytics, topic_report
    )
    if suggestions is None:
        raise HTTPException(404, "Classroom not found")
    return {
        "interventions": suggestions,
        "notice": "These are review suggestions based on recorded quiz results and shared-classroom activity. They are not diagnoses, attendance records, or proof of disengagement. Faculty should review each case before taking action.",
    }


@app.patch("/api/faculty/classrooms/{classroom_id}/interventions/{student_user_id}/{reason_code:path}")
def update_faculty_intervention(
    classroom_id: str, student_user_id: int, reason_code: str,
    req: FacultyInterventionUpdateRequest,
    user: dict = Depends(require_roles("faculty")),
):
    allowed = phase5_store.build_faculty_intervention_suggestions(
        classroom_id, user["id"],
        analytics_store.get_classroom_analytics(classroom_id, user["id"]) or {},
        phase5_store.get_classroom_topic_outcomes(classroom_id, user["id"]) or {},
    )
    if allowed is None:
        raise HTTPException(404, "Classroom not found")
    if not any(int(item["student_user_id"]) == int(student_user_id) and item["reason_code"] == reason_code for item in allowed):
        raise HTTPException(404, "Intervention suggestion not found")
    try:
        updated = phase5_store.update_intervention_action(
            classroom_id, student_user_id, reason_code, user["id"],
            req.status, req.faculty_note,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if updated is None:
        raise HTTPException(404, "Intervention suggestion not found")
    return updated


@app.get("/api/admin/users")
def admin_users(user: dict = Depends(ADMIN_ONLY)):
    return auth_store.list_users()


class ActiveUserRequest(BaseModel):
    is_active: bool


@app.patch("/api/admin/users/{user_id}/active")
def change_user_active(user_id: int, req: ActiveUserRequest, user: dict = Depends(ADMIN_ONLY)):
    if user_id == user["id"] and not req.is_active:
        raise HTTPException(400, "You cannot disable your own active administrator account.")
    if not auth_store.set_user_active(user_id, req.is_active):
        raise HTTPException(404, "User not found")
    return {"user_id": user_id, "is_active": req.is_active}


@app.get("/api/health")
def health():
    from storage.database import database_health
    database = database_health()
    return {
        "status": "ok",
        "database": database,
        "vector_store_backend": os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower(),
        "max_upload_mb": MAX_UPLOAD_MB,
        "youtube_enabled": YOUTUBE_ENABLED,
        "youtube_captions_enabled": True,
        "max_reference_file_mb": MAX_REFERENCE_FILE_MB,
        "max_reference_files": MAX_REFERENCE_FILES,
        "reference_extensions": sorted(REFERENCE_EXTENSIONS),
        "max_document_file_mb": MAX_DOCUMENT_FILE_MB,
        "max_document_files": MAX_DOCUMENT_FILES,
        "document_extensions": sorted(REFERENCE_EXTENSIONS),
    }


def _save_reference_uploads(
    uploads: list[UploadFile],
    remaining_bytes: int | None = None,
    max_files: int = MAX_REFERENCE_FILES,
    max_file_mb: int = MAX_REFERENCE_FILE_MB,
    file_label: str = "lecturer",
) -> list[dict]:
    named_uploads = [item for item in uploads if item and (item.filename or "").strip()]
    if len(named_uploads) > max_files:
        raise HTTPException(400, f"Upload at most {max_files} {file_label} files.")

    paths: list[dict] = []
    max_file_bytes = max_file_mb * 1024 * 1024
    budget = MAX_UPLOAD_MB * 1024 * 1024 if remaining_bytes is None else remaining_bytes
    total_bytes = 0
    try:
        for upload_file in named_uploads:
            supplied_name = (upload_file.filename or "document").replace("\\", "/")
            original_name = os.path.basename(supplied_name) or "document"
            ext = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
            if ext not in REFERENCE_EXTENSIONS:
                accepted = ", ".join(sorted(REFERENCE_EXTENSIONS))
                raise HTTPException(400, f"Unsupported {file_label} document '{original_name}'. Use: {accepted}.")

            path = None
            size = 0
            with tempfile.NamedTemporaryFile(delete=False, suffix="." + ext, prefix="lecturer_material_") as tmp:
                path = tmp.name
                while True:
                    chunk = upload_file.file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    total_bytes += len(chunk)
                    if size > max_file_bytes:
                        raise HTTPException(413, f"'{original_name}' is larger than {max_file_mb} MB.")
                    if total_bytes > budget:
                        raise HTTPException(413, f"The combined upload exceeds {MAX_UPLOAD_MB} MB. Reduce the selected files.")
                    tmp.write(chunk)

            if size == 0:
                os.remove(path)
                raise HTTPException(400, f"'{original_name}' is empty.")
            paths.append({"path": path, "filename": original_name})
        return paths
    except Exception:
        for item in paths:
            try:
                os.remove(item["path"])
            except OSError:
                pass
        if 'path' in locals() and path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
        raise


def extract_reference_text(path: str, filename: str) -> str:
    """Compatibility wrapper for document extraction used by lecture uploads."""
    from utils.document_reader import read_document_text
    return read_document_text(path, filename)


@app.post("/api/lectures/upload")
def upload(file: UploadFile = File(...), reference_files: list[UploadFile] = File(default=[]), user: dict = Depends(STUDENT_OR_ADMIN)):
    ext = (file.filename or "").rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Unsupported file type. Use: " + ", ".join(sorted(ALLOWED_EXTENSIONS)))
    size, limit = 0, MAX_UPLOAD_MB * 1024 * 1024
    with tempfile.NamedTemporaryFile(delete=False, suffix="." + ext) as tmp:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                tmp.close()
                os.remove(tmp.name)
                raise HTTPException(413, f"File is larger than {MAX_UPLOAD_MB} MB.")
            tmp.write(chunk)
        path = tmp.name
    if size == 0:
        os.remove(path)
        raise HTTPException(400, "This file is empty.")
    try:
        notes = _save_reference_uploads(reference_files, remaining_bytes=limit - size)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    job_id, thread = start_job(
        path, False, user["id"], notes,
        display_title=uploaded_lecture_title(file.filename),
    )
    return StreamingResponse(job_events(job_id, thread), media_type="application/x-ndjson")


@app.post("/api/lectures/documents")
def upload_documents(
    files: list[UploadFile] = File(default=[]),
    user: dict = Depends(STUDENT_OR_ADMIN),
):
    """Create a study workspace from PDF, DOCX, PPTX, TXT or Markdown files."""
    if not files:
        raise HTTPException(400, "Choose at least one document to upload.")
    saved_files = _save_reference_uploads(
        files,
        max_files=MAX_DOCUMENT_FILES,
        max_file_mb=MAX_DOCUMENT_FILE_MB,
        file_label="document",
    )
    if not saved_files:
        raise HTTPException(400, "Choose at least one supported document.")
    job_id, thread = start_document_job(saved_files, user["id"])
    return StreamingResponse(job_events(job_id, thread), media_type="application/x-ndjson")


class YouTubeRequest(BaseModel):
    url: str


@app.post("/api/lectures/youtube")
async def from_youtube(request: Request, user: dict = Depends(STUDENT_OR_ADMIN)):
    # Keep support for existing JSON clients while accepting multipart form data
    # from the frontend when lecturer documents are attached.
    content_type = request.headers.get("content-type", "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        url = str(form.get("url", "")).strip()
        reference_uploads = form.getlist("reference_files")
    else:
        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(400, "Provide a YouTube URL.")
        url = str(payload.get("url", "")).strip() if isinstance(payload, dict) else ""
        reference_uploads = []

    if not valid_youtube_url(url):
        raise HTTPException(400, "Please provide a link to a single YouTube video.")
    notes = _save_reference_uploads(reference_uploads)
    job_id, thread = start_job(url, True, user["id"], notes)
    return StreamingResponse(job_events(job_id, thread), media_type="application/x-ndjson")


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    with JOB_LOCK:
        job = dict(JOBS.get(job_id) or {})
    if not job or (user["role"] != "admin" and job.get("owner_user_id") != user["id"]):
        raise HTTPException(404, "Job not found")
    return {k: v for k, v in job.items() if k not in {"owner_user_id", "created_at", "finished_at"}}


# ── Routes: library (My Lectures) ────────────────────────────────────────────
@app.get("/api/lectures")
def lectures(user: dict = Depends(STUDENT_OR_ADMIN)):
    from core.vector_store import list_lectures, get_lecture
    items = list_lectures()
    if user["role"] == "admin":
        return [with_title(l) for l in items]
    owned = [l for l in items if lecture_belongs_to_user(l, user)]
    if user["role"] != "student":
        return [with_title(l) for l in owned]
    result = [with_title(l) for l in owned]
    seen = {str(item.get("id")) for item in result}
    shared_by_lecture: dict[str, list[dict]] = {}
    for resource in classroom_content_store.list_student_shared_resources(user["id"]):
        lecture_id = str(resource.get("lecture_id") or "")
        if not lecture_id:
            continue
        lecture = get_lecture(lecture_id)
        if not lecture:
            continue
        try:
            if int(lecture.get("owner_user_id")) != int(resource.get("faculty_user_id")):
                continue
        except (TypeError, ValueError):
            continue
        shared_by_lecture.setdefault(lecture_id, []).append(resource)
    for lecture_id, resources in shared_by_lecture.items():
        if lecture_id in seen:
            continue
        lecture = get_lecture(lecture_id)
        if not lecture:
            continue
        item = with_title(lecture)
        item["is_shared_classroom_resource"] = True
        item["shared_classrooms"] = [
            {"id": r["classroom_id"], "name": r["classroom_name"]}
            for r in resources
        ]
        result.append(item)
    result.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return result


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@app.patch("/api/lectures/{lecture_id}")
def rename(lecture_id: str, req: RenameRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_owned_lecture_access(lecture_id, user)
    title = req.title.strip()
    if os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower() == "postgres":
        from core.vector_store import rename_lecture
        if not rename_lecture(lecture_id, title):
            raise HTTPException(404, "Lecture not found")
    else:
        with TITLE_LOCK:
            titles = load_titles()
            titles[lecture_id] = title
            save_titles(titles)
    return {"id": lecture_id, "title": title}


def _delete_local_lecture_transcript(lecture: dict) -> None:
    """Remove only transcript files stored inside this project's transcripts folder."""
    raw_path = str(lecture.get("transcript_path") or "").strip()
    if not raw_path or raw_path.startswith(("gs://", "https://", "http://")):
        return

    transcript_root = Path("transcripts").resolve()
    candidate = Path(raw_path.replace("\\", os.sep).replace("/", os.sep)).resolve()
    try:
        candidate.relative_to(transcript_root)
    except ValueError:
        return

    if candidate.is_file():
        candidate.unlink()


@app.delete("/api/lectures/{lecture_id}")
def remove(lecture_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    from core.vector_store import delete_lecture

    lecture = require_owned_lecture_access(lecture_id, user)
    try:
        deleted = delete_lecture(lecture_id)
    except Exception:
        LOGGER.exception("Failed to delete lecture %s from the vector store", lecture_id)
        raise HTTPException(
            500,
            "The lecture could not be deleted from the search index. Please retry.",
        )
    if not deleted:
        raise HTTPException(404, "Lecture not found")

    classroom_content_store.remove_resources_for_lecture(lecture_id)
    try:
        from storage.generation_jobs import cancel_generation_jobs_for_lecture
        cancel_generation_jobs_for_lecture(lecture_id)
    except Exception:
        LOGGER.exception("Lecture %s was deleted, but generation jobs could not be cancelled", lecture_id)

    with TITLE_LOCK:
        titles = load_titles()
        if titles.pop(lecture_id, None) is not None:
            save_titles(titles)

    with RUNTIME_LOCK:
        RUNTIME.pop(lecture_id, None)
        SUMMARIES.pop(lecture_id, None)
        DETAILED_NOTES.pop(lecture_id, None)

    with ENGINE_LOCK:
        for key in [key for key in ENGINES if key[0] == lecture_id]:
            ENGINES.pop(key, None)

    try:
        from storage.generated_content import delete_generated_content
        delete_generated_content(lecture_id)
    except Exception:
        LOGGER.exception("Lecture %s was deleted, but its generated-content cache could not be cleared", lecture_id)

    try:
        _delete_local_lecture_transcript(lecture)
    except OSError:
        LOGGER.exception("Lecture %s was deleted, but its transcript file could not be removed", lecture_id)

    return {"deleted": lecture_id}


# ── Routes: workspace (chat, summary, quiz, evaluation) ──────────────────────
SESSION_ID_PATTERN = r"^[A-Za-z0-9._:-]+$"


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(default="default", min_length=1, max_length=64)
    turn_id: str | None = Field(default=None, max_length=80)
    response_language: Literal["auto", "English", "Hindi", "Hinglish"] = "auto"
    response_style: Literal["balanced", "simple", "exam", "step_by_step"] = "balanced"
    response_length: Literal["concise", "standard", "detailed"] = "standard"

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question cannot be empty or whitespace only.")
        return value

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        value = value.strip()
        if not re.fullmatch(SESSION_ID_PATTERN, value):
            raise ValueError("Session ID may contain only letters, numbers, dots, underscores, colons, and hyphens.")
        return value

    @field_validator("turn_id")
    @classmethod
    def validate_turn_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or not re.fullmatch(SESSION_ID_PATTERN, value):
            raise ValueError("Turn ID contains unsupported characters.")
        return value


def source_payload(docs) -> list[dict]:
    """Serialize retrieved passages with their original source locations."""
    payload = []
    for doc in docs:
        metadata = doc.metadata or {}
        text = doc.page_content
        filename = metadata.get("filename") or metadata.get("source")
        if filename == "unknown":
            filename = None

        # Read legacy location markers too, so older Chroma collections remain
        # useful until the user reprocesses them with the updated chunker.
        page_number = metadata.get("page_number")
        if page_number is None:
            page_match = re.search(r"(?m)^\s*\[Page\s+(\d+)\]", text)
            page_number = int(page_match.group(1)) if page_match else None

        slide_number = metadata.get("slide_number")
        if slide_number is None:
            slide_match = re.search(r"(?m)^\s*\[Slide\s+(\d+)\]", text)
            slide_number = int(slide_match.group(1)) if slide_match else None

        timestamp = metadata.get("start_time_str")
        if timestamp is None:
            time_match = re.search(r"\[(?:(\d{1,3}):)?([0-5]?\d):([0-5]\d)\]", text)
            timestamp = time_match.group(0)[1:-1] if time_match else None

        payload.append({
            "text": text,
            "time": timestamp,
            "source": (metadata.get("source") if metadata.get("source") != "unknown" else None) or filename,
            "filename": filename,
            "source_type": metadata.get("source_type"),
            "page_number": page_number,
            "slide_number": slide_number,
            "chunk_id": metadata.get("document_chunk", metadata.get("chunk_id")),
        })
    return payload


@app.post("/api/lectures/{lecture_id}/chat")
def chat(lecture_id: str, req: ChatRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    """Stream a lecture-grounded answer and durably save each completed turn."""
    lecture = require_lecture_access(lecture_id, user)
    enforce_model_request_limit(user["id"])
    engine = get_engine(lecture_id, req.session_id, user["id"])
    try:
        stream, sources, save = engine.prepare_stream(
            req.question.strip(),
            preferences={
                "response_language": req.response_language,
                "response_style": req.response_style,
                "response_length": req.response_length,
            },
        )
    except Exception as e:
        raise HTTPException(500, friendly_error(e))

    def events():
        yield json.dumps({"type": "sources", "data": source_payload(sources)}) + "\n"
        parts = []
        try:
            for token in stream:
                parts.append(token)
                yield json.dumps({"type": "token", "data": token}) + "\n"
            full_answer = "".join(parts)
            save(full_answer)
            try:
                study_history_store.save_chat_turn(
                    int(user["id"]), str(lecture_id),
                    str(with_title(lecture).get("title") or "Untitled lecture"),
                    req.session_id, req.turn_id or uuid.uuid4().hex,
                    req.question.strip(), full_answer, source_payload(sources),
                )
                yield json.dumps({"type": "done", "history_saved": True}) + "\n"
            except Exception:
                LOGGER.exception("Chat answer completed but could not be saved to history for user %s", user.get("id"))
                yield json.dumps({"type": "history_warning", "data": "Your answer is ready, but chat history could not be saved. Please retry after checking your connection."}) + "\n"
                yield json.dumps({"type": "done", "history_saved": False}) + "\n"
        except Exception as e:
            yield json.dumps({"type": "error", "data": friendly_error(e)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/api/lectures/{lecture_id}/chat-history")
def list_chat_history(lecture_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    return {"conversations": study_history_store.list_chat_conversations(int(user["id"]), str(lecture_id))}


@app.get("/api/lectures/{lecture_id}/chat-history/{session_id}")
def get_chat_history(lecture_id: str, session_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    if not re.fullmatch(SESSION_ID_PATTERN, str(session_id or "")):
        raise HTTPException(404, "Chat history not found")
    if not study_history_store.conversation_exists(int(user["id"]), str(lecture_id), str(session_id)):
        raise HTTPException(404, "Chat history not found")
    return {"session_id": session_id, "turns": study_history_store.list_chat_turns(
        int(user["id"]), str(lecture_id), str(session_id), limit=500
    )}


@app.get("/api/lectures/{lecture_id}/saved-materials")
def list_saved_materials(
    lecture_id: str,
    kind: Literal["summary", "detailed_notes"] = Query(...),
    user: dict = Depends(STUDENT_OR_ADMIN),
):
    require_lecture_access(lecture_id, user)
    runtime = get_runtime(lecture_id)
    from storage.generated_content import documents_fingerprint
    source_hash = documents_fingerprint(runtime["docs"])
    return {"items": study_history_store.list_study_materials(
        int(user["id"]), str(lecture_id), kind, current_source_hash=source_hash
    )}


@app.get("/api/lectures/{lecture_id}/saved-materials/{material_id}")
def get_saved_material(
    lecture_id: str, material_id: str, user: dict = Depends(STUDENT_OR_ADMIN),
):
    require_lecture_access(lecture_id, user)
    material = study_history_store.get_study_material(int(user["id"]), str(lecture_id), str(material_id))
    if not material:
        raise HTTPException(404, "Saved study material not found")
    return material


@app.get("/api/lectures/{lecture_id}/quiz-history")
def list_quiz_history(lecture_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    runtime = get_runtime(lecture_id)
    from storage.generated_content import documents_fingerprint
    current_source_hash = documents_fingerprint(runtime["docs"])
    quizzes = activity_store.list_student_quiz_sessions(int(user["id"]), str(lecture_id))
    for item in quizzes:
        item["is_current"] = bool(
            current_source_hash and item.get("source_hash")
            and str(item["source_hash"]) == current_source_hash
        )
        item.pop("source_hash", None)
    return {"quizzes": quizzes}


@app.get("/api/lectures/{lecture_id}/quiz-history/{quiz_id}")
def get_saved_quiz(lecture_id: str, quiz_id: str, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    session = activity_store.get_quiz_session(str(quiz_id), int(user["id"]), str(lecture_id))
    if not session:
        raise HTTPException(404, "Saved quiz not found")
    safe_questions = [
        {key: value for key, value in question.items() if key not in {"answer", "explanation"}}
        for question in session.get("questions", []) if isinstance(question, dict)
    ]
    attempts = activity_store.list_student_quiz_attempts(int(user["id"]), str(lecture_id), str(quiz_id))
    return {"quiz_id": str(quiz_id), "created_at": session.get("created_at"),
            "questions": safe_questions, "attempts": attempts}


@app.post("/api/lectures/{lecture_id}/chat/reset")
def reset_chat(
    lecture_id: str,
    session_id: str = Query(default="default", min_length=1, max_length=64, pattern=SESSION_ID_PATTERN),
    user: dict = Depends(STUDENT_OR_ADMIN),
):
    require_lecture_access(lecture_id, user)
    key = (str(lecture_id), int(user["id"]), session_id.strip())
    with ENGINE_LOCK:
        ENGINES.pop(key, None)
    return {"reset": True}


@app.get("/api/lectures/{lecture_id}/summary")
def summary(lecture_id: str, refresh: bool = False, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    runtime = get_runtime(lecture_id)
    docs = runtime["docs"]
    try:
        from features.summarizer import summarize
        source_map = _get_shared_lecture_map(lecture_id, docs, runtime, int(user["id"]))
        cached_or_generated = get_or_generate_content(
            lecture_id, "summary", docs,
            lambda source_docs: summarize(
                source_docs,
                dense_retriever=runtime.get("dense"),
                bm25_retriever=runtime.get("bm25"),
                source_map=source_map,
            ),
            refresh=refresh,
            before_generate=lambda: enforce_model_request_limit(user["id"]),
        )
    except Exception as e:
        status = 429 if _exception_status_code(e) == 429 or e.__class__.__name__ in {"TokenBudgetError", "RequestBudgetError"} else 429 if e.__class__.__name__ == "GenerationQueueBusy" else 500
        raise HTTPException(status, friendly_error(e))
    lecture = require_lecture_access(lecture_id, user)
    _record_student_activity(user, lecture_id, "summary_accessed", lecture=lecture)
    history_saved = _persist_user_study_material(user, lecture_id, lecture, docs, "summary", cached_or_generated)
    return {"summary": cached_or_generated, "history_saved": history_saved}


@app.get("/api/lectures/{lecture_id}/detailed-notes")
def detailed_notes(lecture_id: str, refresh: bool = False, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    runtime = get_runtime(lecture_id)
    docs = runtime["docs"]
    try:
        from features.detailed_notes import generate_detailed_notes
        source_map = _get_shared_lecture_map(lecture_id, docs, runtime, int(user["id"]))
        cached_or_generated = get_or_generate_content(
            lecture_id, "detailed_notes", docs,
            lambda source_docs: generate_detailed_notes(
                source_docs,
                dense_retriever=runtime.get("dense"),
                bm25_retriever=runtime.get("bm25"),
                source_map=source_map,
            ),
            refresh=refresh,
            before_generate=lambda: enforce_model_request_limit(user["id"]),
        )
    except Exception as e:
        status = 429 if _exception_status_code(e) == 429 or e.__class__.__name__ in {"TokenBudgetError", "RequestBudgetError"} else 429 if e.__class__.__name__ == "GenerationQueueBusy" else 500
        raise HTTPException(status, friendly_error(e))
    lecture = require_lecture_access(lecture_id, user)
    _record_student_activity(user, lecture_id, "detailed_notes_accessed", lecture=lecture)
    history_saved = _persist_user_study_material(user, lecture_id, lecture, docs, "detailed_notes", cached_or_generated)
    return {"detailed_notes": cached_or_generated, "history_saved": history_saved}


class QuizRequest(BaseModel):
    num_questions: int = Field(default=5, ge=1, le=10)
    refresh: bool = False


@app.post("/api/lectures/{lecture_id}/quiz")
def quiz(lecture_id: str, req: QuizRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    require_lecture_access(lecture_id, user)
    from features.quiz_generator import generate_quiz
    docs = get_runtime(lecture_id)["docs"]
    content_kind = f"quiz_{req.num_questions}"
    try:
        serialized = get_or_generate_content(
            lecture_id,
            content_kind,
            docs,
            lambda source_docs: json.dumps(
                generate_quiz(source_docs, num_questions=req.num_questions),
                ensure_ascii=False,
            ),
            refresh=req.refresh,
            before_generate=lambda: enforce_model_request_limit(user["id"]),
        )
        questions = json.loads(serialized)
    except Exception as e:
        status = 429 if _exception_status_code(e) == 429 or e.__class__.__name__ in {"TokenBudgetError", "RequestBudgetError"} else 429 if e.__class__.__name__ == "GenerationQueueBusy" else 500
        raise HTTPException(status, friendly_error(e))
    if not questions:
        raise HTTPException(502, "The quiz couldn't be generated this time. Please try again.")
    # Keep the legacy synchronous endpoint compatible with the protected quiz
    # workflow too: answer keys and explanations stay server-side until submit.
    try:
        from storage.generated_content import documents_fingerprint
        session, created = activity_store.create_or_get_quiz_session(
            f"sync-{uuid.uuid4().hex}", int(user["id"]), lecture_id, questions,
            source_hash=documents_fingerprint(docs), refresh=req.refresh,
        )
    except ValueError as exc:
        LOGGER.exception("Generated quiz could not be prepared for secure grading")
        raise HTTPException(502, "The quiz could not be prepared safely. Please generate it again.") from exc
    if created and user.get("role") == "student":
        _record_student_activity(
            user, lecture_id, "quiz_generated",
            event_key=f"quiz-generated:{session['id']}",
            lecture=require_lecture_access(lecture_id, user),
        )
    saved_session = activity_store.get_quiz_session(
        str(session["id"]), int(user["id"]), lecture_id
    ) or {}
    saved_questions = saved_session.get("questions") or questions
    safe_questions = [
        {key: value for key, value in question.items() if key not in {"answer", "explanation"}}
        for question in saved_questions if isinstance(question, dict)
    ]
    return {"questions": safe_questions, "quiz_id": session["id"]}


@app.post("/api/lectures/{lecture_id}/quiz/attempts")
def submit_quiz_attempt(
    lecture_id: str,
    req: QuizAttemptSubmitRequest,
    user: dict = Depends(STUDENT_OR_ADMIN),
):
    lecture = require_lecture_access(lecture_id, user)
    try:
        return activity_store.save_quiz_attempt(
            session_id=req.quiz_id,
            student_user_id=int(user["id"]),
            lecture_id=lecture_id,
            submission_id=req.submission_id,
            answers=req.answers,
            lecture_title=str(with_title(lecture).get("title") or ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class GenerationStartRequest(BaseModel):
    refresh: bool = False


class QuizGenerationStartRequest(GenerationStartRequest):
    num_questions: int = Field(default=5, ge=1, le=10)


def _enqueue_generation_job(lecture_id: str, job_type: str, request_data: dict, user: dict) -> dict:
    from storage.generation_jobs import (
        GenerationJobLimitReached,
        GenerationJobQueueFull,
        create_generation_job,
    )
    lecture = require_lecture_access(lecture_id, user)
    # Use lightweight lecture-registry metadata here so job creation returns
    # immediately; expensive vector-store loading happens in the worker.
    dedupe_key = _generation_job_dedupe_key(user["id"], lecture_id, job_type, lecture)
    try:
        job, existing = create_generation_job(
            owner_user_id=int(user["id"]),
            lecture_id=lecture_id,
            job_type=job_type,
            request=request_data,
            dedupe_key=dedupe_key,
        )
    except GenerationJobQueueFull as exc:
        raise HTTPException(429, str(exc))
    except GenerationJobLimitReached as exc:
        raise HTTPException(429, str(exc))
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "stage": job["stage"],
        "progress": job["progress"],
        "existing": existing,
    }


@app.post("/api/lectures/{lecture_id}/summary/jobs", status_code=202)
def start_summary_job(lecture_id: str, req: GenerationStartRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    return _enqueue_generation_job(lecture_id, "summary", req.model_dump(), user)


@app.post("/api/lectures/{lecture_id}/detailed-notes/jobs", status_code=202)
def start_detailed_notes_job(lecture_id: str, req: GenerationStartRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    return _enqueue_generation_job(lecture_id, "detailed_notes", req.model_dump(), user)


@app.post("/api/lectures/{lecture_id}/quiz/jobs", status_code=202)
def start_quiz_job(lecture_id: str, req: QuizGenerationStartRequest, user: dict = Depends(STUDENT_OR_ADMIN)):
    return _enqueue_generation_job(
        lecture_id,
        f"quiz_{req.num_questions}",
        req.model_dump(),
        user,
    )


@app.get("/api/generation-jobs/{job_id}")
def generation_job_status(
    job_id: str,
    user: dict = Depends(STUDENT_OR_ADMIN),
    partial_after: int = 0,
):
    from storage.generation_jobs import get_generation_checkpoint, get_generation_job
    if partial_after < 0:
        raise HTTPException(422, "partial_after must be zero or greater")

    job = get_generation_job(job_id)
    if not job or (user["role"] != "admin" and int(job["owner_user_id"]) != int(user["id"])):
        raise HTTPException(404, "Generation job not found")

    partial_full = ""
    if job.get("job_type") in {"summary", "detailed_notes"} and job.get("status") in {"queued", "running"}:
        partial_full = get_generation_checkpoint(job_id, "partial-output") or ""
    partial_reset = partial_after > len(partial_full)
    partial_delta = partial_full if partial_reset else partial_full[partial_after:]
    result = job.get("result")
    if job.get("status") == "done" and isinstance(result, dict):
        job_type = str(job.get("job_type") or "")
        lecture_id = str(job.get("lecture_id") or "")
        if job_type in {"summary", "detailed_notes"} and user.get("role") == "student":
            event_type = "summary_accessed" if job_type == "summary" else "detailed_notes_accessed"
            lecture = None
            try:
                from core.vector_store import get_lecture
                lecture = get_lecture(lecture_id)
            except Exception:
                LOGGER.debug("Could not load lecture title for activity event", exc_info=True)
            _record_student_activity(
                user, lecture_id, event_type,
                event_key=f"generation-job:{job['job_id']}:{event_type}",
                lecture=lecture,
            )
        elif job_type.startswith("quiz_") and isinstance(result.get("questions"), list):
            try:
                session_id = str(result.get("quiz_id") or "")
                session_owner_id = int(job["owner_user_id"])
                session = activity_store.get_quiz_session(
                    session_id, session_owner_id, lecture_id
                ) if session_id else None
                if session is None:
                    # Backward compatibility for generation jobs completed by
                    # an older worker before the durable-quiz migration.
                    legacy_source_hash = str(result.get("source_hash") or "")
                    if not legacy_source_hash:
                        try:
                            from storage.generated_content import documents_fingerprint
                            legacy_source_hash = documents_fingerprint(get_runtime(lecture_id)["docs"])
                        except Exception:
                            LOGGER.debug("Could not fingerprint lecture for legacy quiz session", exc_info=True)
                    session, _created = activity_store.create_or_get_quiz_session(
                        str(job["job_id"]), session_owner_id, lecture_id, result["questions"],
                        source_hash=legacy_source_hash,
                        refresh=bool((job.get("request") or {}).get("refresh")),
                    )
                    session = activity_store.get_quiz_session(
                        str(session["id"]), session_owner_id, lecture_id
                    ) or session
                if user.get("role") == "student":
                    lecture = None
                    try:
                        from core.vector_store import get_lecture
                        lecture = get_lecture(lecture_id)
                    except Exception:
                        LOGGER.debug("Could not load lecture title for quiz activity", exc_info=True)
                    _record_student_activity(
                        user, lecture_id, "quiz_generated",
                        event_key=f"quiz-generated:{session['id']}",
                        lecture=lecture,
                    )
                # The answer key and explanations remain in the private quiz
                # session. The generation-job result contains safe questions only.
                stored_questions = session.get("questions") or result["questions"]
                safe_questions = [
                    {key: value for key, value in question.items() if key not in {"answer", "explanation"}}
                    for question in stored_questions if isinstance(question, dict)
                ]
                result = {"questions": safe_questions, "quiz_id": session["id"]}
            except Exception:
                LOGGER.exception("Could not prepare a secure quiz session for job %s", job.get("job_id"))
                raise HTTPException(500, "The quiz could not be prepared for score tracking. Please generate it again.")
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "stage": job["stage"],
        "progress": int(job.get("progress") or 0),
        "result": result,
        "error": job.get("error"),
        "attempts": int(job.get("attempts") or 0),
        "partial_delta": partial_delta,
        "partial_length": len(partial_full),
        "partial_reset": partial_reset,
    }


class EvalItem(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    ground_truth: str = Field(min_length=1, max_length=5000)

    @field_validator("question", "ground_truth")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty or whitespace only.")
        return value


class EvalRequest(BaseModel):
    items: list[EvalItem] = Field(min_length=1, max_length=20)


@app.post("/api/lectures/{lecture_id}/evaluate")
def evaluate(lecture_id: str, req: EvalRequest, user: dict = Depends(ADMIN_ONLY)):
    require_lecture_access(lecture_id, user)
    enforce_model_request_limit(user["id"])
    from features.evaluator import quick_evaluate
    eval_session_id = "eval-" + uuid.uuid4().hex[:8]
    engine = get_engine(lecture_id, eval_session_id, user["id"])  # fresh, user-scoped memory
    items = [i.model_dump() for i in req.items if i.question.strip() and i.ground_truth.strip()]
    if not items:
        raise HTTPException(400, "Each test row needs both a question and an expected answer.")
    try:
        scores = quick_evaluate(engine, items)
    except Exception as e:
        raise HTTPException(500, f"Evaluation failed. {friendly_error(e)}")
    finally:
        with ENGINE_LOCK:
            ENGINES.pop((str(lecture_id), int(user["id"]), eval_session_id), None)
    return {"scores": scores, "n": len(items)}


class FarmCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    location: str = Field(default="", max_length=200)
    crop: str = Field(default="", max_length=120)
    soil_moisture: float | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = Field(default=None, ge=-50, le=80)
    humidity_pct: float | None = Field(default=None, ge=0, le=100)
    notes: str = Field(default="", max_length=5000)


class FarmUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    location: str | None = Field(default=None, max_length=200)
    crop: str | None = Field(default=None, max_length=120)
    soil_moisture: float | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = Field(default=None, ge=-50, le=80)
    humidity_pct: float | None = Field(default=None, ge=0, le=100)
    notes: str | None = Field(default=None, max_length=5000)


@app.get("/api/farms")
def farms(user: dict = Depends(FARMER_ONLY)):
    return auth_store.list_farms(user["id"])


@app.post("/api/farms")
def create_farm(req: FarmCreateRequest, user: dict = Depends(FARMER_ONLY)):
    data = req.model_dump()
    data["name"] = data["name"].strip()
    if not data["name"]:
        raise HTTPException(400, "Farm name cannot be empty.")
    return auth_store.create_farm(user["id"], data)


@app.get("/api/farms/{farm_id}")
def farm_detail(farm_id: str, user: dict = Depends(FARMER_ONLY)):
    farm = auth_store.get_farm(farm_id)
    if not farm or farm["owner_user_id"] != user["id"]:
        raise HTTPException(404, "Farm not found")
    return farm


@app.patch("/api/farms/{farm_id}")
def edit_farm(farm_id: str, req: FarmUpdateRequest, user: dict = Depends(FARMER_ONLY)):
    current = auth_store.get_farm(farm_id)
    if not current or current["owner_user_id"] != user["id"]:
        raise HTTPException(404, "Farm not found")
    updated = auth_store.update_farm(farm_id, user["id"], req.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(404, "Farm not found")
    return updated


@app.delete("/api/farms/{farm_id}")
def remove_farm(farm_id: str, user: dict = Depends(FARMER_ONLY)):
    farm = auth_store.get_farm(farm_id)
    if not farm or farm["owner_user_id"] != user["id"]:
        raise HTTPException(404, "Farm not found")
    if not auth_store.delete_farm(farm_id, user["id"]):
        raise HTTPException(404, "Farm not found")
    return {"deleted": farm_id}


# ── Optional: serve the frontend from the same server (one deployment, no CORS) ─
if os.path.isdir("frontend"):
    app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")