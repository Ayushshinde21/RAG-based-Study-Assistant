import os
import tempfile
import threading
import time
import unittest
from unittest import mock


class TestDurableGenerationJobs(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "DATABASE_BACKEND": "sqlite",
            "STUDY_CONTENT_DB_PATH": os.path.join(self.temp_dir.name, "jobs.sqlite3"),
            "GENERATION_MAX_ACTIVE_JOBS_PER_USER": "3",
            "GENERATION_MAX_ACTIVE_JOBS_TOTAL": "10",
        })
        self.env.start()
        from storage import generation_jobs
        generation_jobs._INITIALIZED_CONFIG = None
        self.jobs = generation_jobs

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_job_survives_new_database_connection_and_deduplicates_active_work(self):
        job, existing = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="summary",
            request={"refresh": False}, dedupe_key="same-source",
        )
        self.assertFalse(existing)
        second, existing = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="summary",
            request={"refresh": False}, dedupe_key="same-source",
        )
        self.assertTrue(existing)
        self.assertEqual(job["job_id"], second["job_id"])
        self.assertEqual(self.jobs.get_generation_job(job["job_id"])["status"], "queued")

    def test_claim_updates_progress_and_persists_result(self):
        job, _ = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="summary",
            request={}, dedupe_key="claim-test",
        )
        claimed = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertEqual(claimed["job_id"], job["job_id"])
        self.assertEqual(claimed["attempts"], 1)
        self.jobs.update_generation_job(job["job_id"], stage="Generating section 2", progress=50)
        self.jobs.complete_generation_job(job["job_id"], {"summary": "# Notes"})
        saved = self.jobs.get_generation_job(job["job_id"])
        self.assertEqual(saved["status"], "done")
        self.assertEqual(saved["progress"], 100)
        self.assertEqual(saved["result"], {"summary": "# Notes"})

    def test_expired_lease_is_reclaimed_after_worker_restart(self):
        job, _ = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="detailed_notes",
            request={}, dedupe_key="lease-test",
        )
        first = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertEqual(first["attempts"], 1)
        import sqlite3
        conn = sqlite3.connect(os.environ["STUDY_CONTENT_DB_PATH"])
        conn.execute("UPDATE study_generation_jobs SET lease_until=? WHERE job_id=?", (time.time() - 1, job["job_id"]))
        conn.commit()
        conn.close()
        recovered = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertEqual(recovered["job_id"], job["job_id"])
        self.assertEqual(recovered["attempts"], 2)

    def test_checkpoint_data_is_persisted_for_partial_resume(self):
        job, _ = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="summary",
            request={}, dedupe_key="checkpoint-test",
        )
        self.jobs.save_generation_checkpoint(job["job_id"], "map:2", "completed section")
        self.assertEqual(self.jobs.get_generation_checkpoint(job["job_id"], "map:2"), "completed section")
        self.jobs.delete_generation_checkpoints(job["job_id"])
        self.assertIsNone(self.jobs.get_generation_checkpoint(job["job_id"], "map:2"))

    def test_capacity_deferral_requeues_without_consuming_a_retry_attempt(self):
        job, _ = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="summary",
            request={}, dedupe_key="capacity-deferral-test",
        )
        claimed = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertEqual(claimed["attempts"], 1)
        self.jobs.save_generation_checkpoint(job["job_id"], "map:1", "saved section")

        self.jobs.defer_generation_job(
            job["job_id"], reason="Waiting for a Groq rate-limit window", retry_delay=2
        )
        saved = self.jobs.get_generation_job(job["job_id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["attempts"], 0)
        self.assertIsNone(saved["error"])
        self.assertEqual(
            self.jobs.get_generation_checkpoint(job["job_id"], "map:1"),
            "saved section",
        )

        import sqlite3
        conn = sqlite3.connect(os.environ["STUDY_CONTENT_DB_PATH"])
        conn.execute("UPDATE study_generation_jobs SET available_at=0 WHERE job_id=?", (job["job_id"],))
        conn.commit()
        conn.close()
        reclaimed = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertEqual(reclaimed["job_id"], job["job_id"])
        self.assertEqual(reclaimed["attempts"], 1)

    def test_transient_failure_is_requeued_and_terminal_failure_is_saved(self):
        job, _ = self.jobs.create_generation_job(
            owner_user_id=7, lecture_id="lecture-a", job_type="quiz_5",
            request={}, dedupe_key="retry-test",
        )
        self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.jobs.fail_generation_job(job["job_id"], error="temporary provider issue", retryable=True, retry_delay=1)
        saved = self.jobs.get_generation_job(job["job_id"])
        self.assertEqual(saved["status"], "queued")
        import sqlite3
        conn = sqlite3.connect(os.environ["STUDY_CONTENT_DB_PATH"])
        conn.execute("UPDATE study_generation_jobs SET available_at=0 WHERE job_id=?", (job["job_id"],))
        conn.commit()
        conn.close()
        self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.jobs.fail_generation_job(job["job_id"], error="invalid request", retryable=False)
        self.assertEqual(self.jobs.get_generation_job(job["job_id"])["status"], "error")

    def test_only_configured_number_of_jobs_can_be_running(self):
        for index in range(2):
            self.jobs.create_generation_job(
                owner_user_id=7, lecture_id=f"lecture-{index}", job_type="summary",
                request={}, dedupe_key=f"multi-{index}",
            )
        first = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        second = self.jobs.claim_next_generation_job(lease_seconds=120, max_running=1)
        self.assertIsNotNone(first)
        self.assertIsNone(second)


class TestDatabaseGroqLimiter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "DATABASE_BACKEND": "sqlite",
            "STUDY_CONTENT_DB_PATH": os.path.join(self.temp_dir.name, "limiter.sqlite3"),
            "GROQ_TPM_BUDGET": "6000",
            "GROQ_TPD_BUDGET": "180000",
            "GROQ_RPM_BUDGET": "24",
            "GROQ_RPD_BUDGET": "800",
            "GROQ_QUEUE_WAIT_SECONDS": "5",
        })
        self.env.start()
        from storage import groq_limiter
        groq_limiter._INITIALIZED_CONFIG = None
        self.limiter = groq_limiter
        from core.llm import _DatabaseTokenRequestScheduler
        self.scheduler_type = _DatabaseTokenRequestScheduler

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_existing_sqlite_scheduler_table_is_migrated_with_started_at(self):
        import sqlite3
        conn = sqlite3.connect(os.environ["STUDY_CONTENT_DB_PATH"])
        conn.executescript("""
            CREATE TABLE study_groq_scheduler_state (
                lock_id INTEGER PRIMARY KEY,
                cooldown_until REAL NOT NULL DEFAULT 0
            );
            INSERT INTO study_groq_scheduler_state(lock_id,cooldown_until) VALUES (1,0);
            CREATE TABLE study_groq_request_slots (
                request_id TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                reserved_tokens INTEGER NOT NULL,
                actual_tokens INTEGER,
                status TEXT NOT NULL,
                lease_until REAL,
                provider_status INTEGER
            );
        """)
        conn.commit()
        conn.close()

        self.limiter._INITIALIZED_CONFIG = None
        self.limiter.initialize_groq_limiter()
        conn = sqlite3.connect(os.environ["STUDY_CONTENT_DB_PATH"])
        columns = {row[1] for row in conn.execute("PRAGMA table_info(study_groq_request_slots)")}
        conn.close()
        self.assertIn("started_at", columns)

    def test_two_scheduler_instances_share_one_inflight_slot_fifo(self):
        with mock.patch.dict(os.environ, {"GROQ_MAX_INFLIGHT_REQUESTS": "1"}):
            first_scheduler = self.scheduler_type()
            second_scheduler = self.scheduler_type()
        first = first_scheduler.acquire("first request", 100)
        acquired = threading.Event()
        errors = []

        def second_request():
            try:
                reservation = second_scheduler.acquire("second request", 100)
                acquired.set()
                second_scheduler.finish(reservation, actual_tokens=80)
            except Exception as exc:
                errors.append(exc)

        worker = threading.Thread(target=second_request)
        worker.start()
        self.assertFalse(acquired.wait(timeout=0.1))
        first_scheduler.finish(first, actual_tokens=75)
        worker.join(timeout=2)
        self.assertTrue(acquired.is_set())
        self.assertEqual(errors, [])

    def test_database_scheduler_allows_configured_two_inflight_requests(self):
        with mock.patch.dict(os.environ, {"GROQ_MAX_INFLIGHT_REQUESTS": "2"}):
            first_scheduler = self.scheduler_type()
            second_scheduler = self.scheduler_type()
            first = first_scheduler.acquire("first request", 100)
            second = second_scheduler.acquire("second request", 100)
            third_acquired = threading.Event()
            errors = []

            def third_request():
                try:
                    reservation = second_scheduler.acquire("third request", 100)
                    third_acquired.set()
                    second_scheduler.finish(reservation, actual_tokens=80)
                except Exception as exc:
                    errors.append(exc)

            worker = threading.Thread(target=third_request)
            worker.start()
            self.assertFalse(third_acquired.wait(timeout=0.1))
            first_scheduler.finish(first, actual_tokens=75)
            self.assertTrue(third_acquired.wait(timeout=2))
            second_scheduler.finish(second, actual_tokens=75)
            worker.join(timeout=2)
            self.assertEqual(errors, [])

    def test_provider_cooldown_is_shared_between_scheduler_instances(self):
        first_scheduler = self.scheduler_type()
        reservation = first_scheduler.acquire("first request", 100)

        class Provider429(Exception):
            status_code = 429
            headers = {"retry-after": "1s"}

        first_scheduler.finish(reservation, error=Provider429("too many requests"))
        next_slot = self.limiter.create_waiting_slot(100)
        admitted, wait_for, error = self.limiter.try_acquire_slot(
            next_slot, tpm=6000, tpd=180000, rpm=24, rpd=800, lease_seconds=120
        )
        self.assertFalse(admitted)
        self.assertGreater(wait_for, 0)
        self.assertIsNone(error)
        self.limiter.cancel_slot(next_slot)


class TestApiGenerationJobEndpoints(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "DATABASE_BACKEND": "sqlite",
            "STUDY_CONTENT_DB_PATH": os.path.join(self.temp_dir.name, "api-jobs.sqlite3"),
        })
        self.env.start()
        from storage import generation_jobs
        generation_jobs._INITIALIZED_CONFIG = None
        import api
        self.api = api

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_summary_job_returns_immediately_without_loading_vector_runtime(self):
        user = {"id": 11, "role": "student"}
        lecture = {
            "id": "lecture-async",
            "collection_name": "lecture-async",
            "created_at": "2026-12-06T00:00:00Z",
            "num_chunks": 120,
            "source_files": [],
        }
        with mock.patch.object(self.api, "require_lecture_access", return_value=lecture), \
             mock.patch.object(self.api, "get_runtime") as load_runtime:
            response = self.api.start_summary_job(
                "lecture-async", self.api.GenerationStartRequest(refresh=False), user
            )
        self.assertEqual(response["status"], "queued")
        self.assertTrue(response["job_id"])
        load_runtime.assert_not_called()

        status = self.api.generation_job_status(response["job_id"], user)
        self.assertEqual(status["status"], "queued")
        self.assertEqual(status["progress"], 0)

    def test_generation_status_returns_only_new_partial_output(self):
        user = {"id": 11, "role": "student"}
        lecture = {
            "id": "lecture-partial",
            "collection_name": "lecture-partial",
            "created_at": "2026-12-06T00:00:00Z",
            "num_chunks": 50,
            "source_files": [],
        }
        with mock.patch.object(self.api, "require_lecture_access", return_value=lecture):
            response = self.api.start_summary_job(
                "lecture-partial", self.api.GenerationStartRequest(refresh=False), user
            )
        from storage.generation_jobs import save_generation_checkpoint
        save_generation_checkpoint(response["job_id"], "partial-output", "abcdef")
        status = self.api.generation_job_status(response["job_id"], user, partial_after=2)
        self.assertEqual(status["partial_delta"], "cdef")
        self.assertEqual(status["partial_length"], 6)
        self.assertFalse(status["partial_reset"])

    def test_generation_job_status_is_owner_scoped(self):
        user = {"id": 11, "role": "student"}
        lecture = {
            "id": "lecture-async-2",
            "collection_name": "lecture-async-2",
            "created_at": "2026-12-06T00:00:00Z",
            "num_chunks": 8,
            "source_files": [],
        }
        with mock.patch.object(self.api, "require_lecture_access", return_value=lecture):
            response = self.api.start_summary_job(
                "lecture-async-2", self.api.GenerationStartRequest(refresh=False), user
            )
        with self.assertRaises(self.api.HTTPException) as raised:
            self.api.generation_job_status(response["job_id"], {"id": 12, "role": "student"})
        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
