# Phase 3 — Student activity and quiz score tracking

Phase 3 adds classroom-scoped learning activity and persistent quiz results on top of the Phase 1 membership system and Phase 2 shared-resource system. The activity view is deliberately limited to student use of lectures that are currently shared with that student's enrolled classroom(s).

## Included capabilities

- Record when a student opens a shared classroom lecture.
- Record Summary and Detailed Notes access for shared classroom lectures.
- Record quiz generation for shared classroom lectures.
- Persist student quiz attempts and server-calculated scores.
- Show a recent activity feed and saved quiz attempts to the faculty member who owns the classroom.
- Show students a notice describing which learning events are visible to their faculty.
- Keep private student uploads and Chat conversation text out of the faculty activity feed.

## Event tracking scope

Tracked event types are:

- `lecture_opened`
- `summary_accessed`
- `detailed_notes_accessed`
- `quiz_generated`
- `quiz_attempted`

The browser may report only the lecture-open event through `POST /api/activity/events`. Summary, Detailed Notes, quiz generation, and quiz-attempt events are recorded by the API as part of their respective operations. Every event is associated only with active classrooms that share the lecture and currently contain the student as a member. An idempotency key prevents repeat job polling or retried event submissions from creating duplicate records.

The feature does not record Chat prompts or conversation text, private uploads, or activity on a private lecture that is not shared with one of the student's classrooms. Event metadata is minimized to the lecture title and event-specific information needed for the faculty feed.

## Quiz scoring and answer-key protection

Generated quiz answer keys are stored in the server-side `student_quiz_sessions` table. The asynchronous and legacy synchronous quiz endpoints return question text, answer options, and a `quiz_id`; they do not return the correct answer or explanation before submission.

The browser submits the selected options to `POST /api/lectures/{lecture_id}/quiz/attempts`. The server verifies that the quiz session belongs to the submitting account and lecture, grades the answers using the stored answer key, and persists the score and per-question result. Correct answers and explanations are returned only after that submission is accepted.

A submission identifier makes retrying the same submission idempotent. The score is recorded against each active classroom that currently shares the lecture. If the student is using a lecture that is not shared with a classroom, the personal quiz attempt can still be saved but it is not shown in a classroom feed.

## Faculty activity view

The faculty classroom detail page includes:

- A recent learning-activity feed with student, event type, lecture, and event time.
- A quiz-attempt list with student, lecture, number of questions, score, percentage, and submission time.

Only the faculty owner of the classroom can request its activity feed. A different faculty account receives a not-found response rather than classroom activity data.

## Database migration

Application initialization creates three new tables in the configured authentication database:

- `student_activity_events`
- `student_quiz_sessions`
- `student_quiz_attempts`

The migration uses `CREATE TABLE IF NOT EXISTS` and indexes. It is additive and does not rewrite existing account/session, classroom/member/invitation, classroom-resource/announcement, lecture, transcript, ChromaDB, PostgreSQL/pgvector, or generated-content records. SQLite and PostgreSQL authentication database backends are supported by the same storage adapter.

## API endpoints

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/api/activity/events` | Student | Record an allowed shared-lecture open event |
| GET | `/api/faculty/classrooms/{classroom_id}/activity` | Owning faculty | Read classroom events and quiz attempts |
| POST | `/api/lectures/{lecture_id}/quiz/attempts` | Student, faculty, admin | Submit answers for server-side grading and persistence |

The existing synchronous quiz route and background generation-job route both issue protected quiz sessions. The existing quiz generator, RAG retrieval, model routing, and question-generation prompts are not changed by this phase.

## Privacy and access controls

- The activity store writes events only when a student is an active member of a classroom that currently shares the lecture.
- Faculty can query only classrooms they own.
- Quiz sessions are bound to the account and lecture for which they were created.
- Faculty feeds do not include raw selected answer payloads, correct-answer keys, Chat prompts, or private upload content.
- The student classroom page explains which events are visible to faculty.
- Existing lecture access checks still run before activity is recorded or quiz attempts are submitted.

## Verification

Focused regression tests:

```bash
python -m unittest tests.test_activity_tracking tests.test_classrooms tests.test_classroom_content tests.test_auth_store tests.test_access_control tests.test_frontend_ux tests.test_generation_jobs tests.test_lecture_deletion -v
```

Run the full project suite using:

```bash
python run_tests.py
```

The full suite requires all dependencies in `requirements.txt`; in particular, the existing RAG test modules import `langchain_core` and `langchain_text_splitters`.

### Results from the Phase 3 packaging check

- Focused Phase 1–3, authentication, authorization, frontend, generation-job, and lecture-deletion regression suite: **67 passed**.
- Python compilation checks for the modified API, auth store, activity store, and Phase 3 tests: passed.
- Frontend JavaScript syntax check (`node --check frontend/script.js`): passed.
- Additive SQLite migration check against a copy of the Phase 2 database: the three Phase 3 tables were created; all pre-existing table record counts were unchanged.
- Full project runner: **195 passed, 12 skipped, 5 import errors**. The five import errors were existing RAG test modules blocked because `langchain_core` and `langchain_text_splitters` are not installed in the packaging environment. Install the project's `requirements.txt` in the local development environment and rerun `python run_tests.py` for the complete dependency-backed result.
