# Accounts, roles, and data access

## Roles

- **Student:** can register, sign in, upload lecture recordings or YouTube links, process lecturer documents, and view/update/delete only lectures owned by that account. Students can join a faculty classroom with an invitation code during signup or later from **My Classrooms**. A student can see only the classrooms to which that student is enrolled; students cannot browse a classroom roster or manage its invitation codes.
- **Faculty:** can register, sign in, use the same study tools, and view/update/delete only lectures owned by that account. Faculty can also create and manage their own classrooms, issue/revoke invitation codes, view the roster for those classrooms, remove students from those classrooms, and view classroom analytics and progress reports derived from tracked shared-lecture activity and server-graded quiz attempts. Faculty accounts do not receive administrator permissions.
- **Farmer (legacy):** existing farmer accounts can still sign in and manage only their own farm records. Farmer is no longer offered in public registration. Farm readings are entered manually; no physical sensor or IoT gateway is connected by this change.
- **Admin:** can view and manage user accounts and access the lecture library. Admin accounts cannot be created by public registration.

The role checks are enforced by FastAPI. Hiding navigation links in the browser is not the security control. Existing lecture registry entries without `owner_user_id` are treated as legacy data and remain visible to admins only until an administrator deliberately migrates/assigns them.

## Phase 1 classroom behavior

- Faculty creates a classroom with a name and subject; department, semester, and academic year are optional metadata.
- Invitation codes default to a 30-day lifetime and a maximum of 100 successful enrollments. Faculty can choose 1–365 days and 1–5,000 uses through the classroom page. Codes can be revoked.
- Codes are generated using cryptographically secure randomness and only their SHA-256 hashes are stored. The plaintext code is returned once when generated; faculty should copy it before leaving the page.
- Students may enter a code on signup or join later from **My Classrooms**. A single student can join more than one classroom. Re-using a code for a classroom the student has already joined is idempotent and does not consume another use.
- Faculty can see the enrolled students' names, email addresses, and join dates only in classrooms they own. Faculty can remove a student from their own classroom. Students cannot view the roster.
- Classroom membership is stored in separate `classrooms`, `classroom_members`, and `classroom_invites` tables in the configured authentication database. The migration is additive and does not rewrite existing account, session, lecture, transcript, vector, or generated-content records.
- Classroom membership does not grant access to a student's private lectures or chat history. Phase 2 shared resources are references to faculty-owned processed lectures; they do not transfer ownership.

The API endpoints are `GET /api/classrooms`, `POST /api/classrooms/join`, `POST /api/faculty/classrooms`, `GET /api/faculty/classrooms/{classroom_id}`, `POST /api/faculty/classrooms/{classroom_id}/invites`, and faculty-scoped `DELETE` endpoints for revoking an invite or removing a member. State-changing endpoints use the existing CSRF protection.


## Local setup

1. Copy `.env.example` to `.env`.
2. Set `ADMIN_EMAIL` and a unique `ADMIN_PASSWORD` of at least 12 characters. Do not commit `.env`.
3. Keep `SESSION_COOKIE_SECURE=0` for local HTTP development only. Set it to `1` behind HTTPS in production.
4. Install the requirements and run `uvicorn api:app --reload --port 8000` from this directory.
5. Open `http://127.0.0.1:8000`. Restart the API after changing the bootstrap admin variables.
6. Sign up through **Create account** for student or faculty accounts. Admins sign in with the bootstrap credentials.

Accounts use PBKDF2 password hashes, random server-side sessions, HttpOnly cookies, SameSite=Strict, session expiry, a CSRF token for state-changing requests, and a bounded per-process login/signup rate limit. Disabling an account revokes its active sessions. API responses also receive basic browser security headers, and API responses are marked `Cache-Control: no-store`.

The API refuses to start when `APP_ENV=production` but `SESSION_COOKIE_SECURE` is not `1`. The supplied Dockerfile sets both production values. Keep `APP_ENV=development` and `SESSION_COOKIE_SECURE=0` only for local HTTP development.

Uploaded DOCX/PPTX ZIP containers are checked for invalid archives, excessive entry counts, and excessive expanded sizes before parsing. Unknown internal processing errors return a generic message to users rather than exposing local paths or provider exception details. Retrieved document text is explicitly treated as untrusted data in the LLM prompt; this is a mitigation, not a guarantee against prompt injection.

## Important production limitations

- Local development defaults to SQLite (`auth.sqlite3`) and ChromaDB (`chroma_db`). For a Cloud Run deployment, this project now includes an optional PostgreSQL + pgvector backend for accounts, sessions, farms, lecture metadata, and indexed chunks. Configure and migrate it using `PHASE5_PART7_CLOUD_RUN.md`; do not assume existing local data has been migrated merely because the backend is enabled.
- Login throttling, model-request limits, processing-job limits, and job history remain process-local; they do not enforce global limits across multiple workers or instances. Runtime retrievers and chat engines are also process-local, but the runtime retriever cache is bounded by `MAX_RUNTIME_LECTURES` and evicted engines are released. Generated summaries and detailed notes are persisted with a source fingerprint: PostgreSQL shares them across instances, while local SQLite mode stores them in `study_content.sqlite3` and is not a cross-instance cache. A durable queue/worker and shared rate limiter are still required before horizontal scaling.
- Original uploads and generated transcripts are processed from temporary local files and deleted after indexing. PostgreSQL stores indexed chunks, embeddings, and lecture metadata; this revision does not copy original uploads or transcripts to Cloud Storage.
- Configure HTTPS, `SESSION_COOKIE_SECURE=1`, exact `FRONTEND_ORIGINS`, backups, retention/deletion procedures, monitoring, and a password recovery process before a public launch.
- The farm screen stores manual readings and notes; it does not ingest live farm sensor data, verify sensor measurements, or control irrigation hardware.
- Existing lecture registry items without an owner are hidden from students and faculty. Admins can see them. Review legacy entries and assign them only after confirming ownership.


## Phase 3 student activity and quiz scoring

- Faculty can view a recent learning-activity feed and saved quiz-attempt scores only for classrooms they own.
- Activity events cover student opens of shared classroom lectures, Summary and Detailed Notes access, quiz generation, and quiz attempts. The API records an event only for an active classroom that currently shares the lecture and currently contains the student.
- Private student uploads and Chat conversation text are not included in the faculty activity feed. A disclosure is shown to students on the classroom page.
- Quiz answer keys are stored server-side. Both the background quiz route and the synchronous quiz route return questions/options without answer keys; the server calculates and saves the score after submission.
- The Phase 3 migration adds `student_activity_events`, `student_quiz_sessions`, and `student_quiz_attempts` to the authentication database. It does not rewrite existing user, session, classroom, resource, announcement, lecture, or vector records.
- See [`PHASE3_ACTIVITY_AND_QUIZ_TRACKING.md`](PHASE3_ACTIVITY_AND_QUIZ_TRACKING.md) for event types, API routes, storage details, and verification steps.


## Phase 4 faculty analytics and progress reports

Faculty analytics are read-only summaries of existing Phase 1-3 classroom records. Access requires the signed-in `faculty` role and ownership of the requested classroom. Individual reports are available only for students who are currently enrolled in that faculty-owned classroom.

The classroom overview includes the current roster size, students with recorded activity in the last seven days, saved learning-activity event counts, saved quiz-attempt counts, mean quiz-attempt percentage, six-week quiz-attempt trend, and quiz-score distribution. The student view includes recorded activity counts, distinct shared lecture IDs with tracked events, saved quiz-attempt history, average/latest quiz percentages, and last recorded activity. CSV exports are available for classroom and individual-student progress.

These values describe recorded events and submitted quizzes; they are not proof of study time, lecture completion, attendance, or mastery. The activity feed excludes private uploads and Chat conversation text. Classroom aggregates and reports use only currently enrolled students; records left behind after a student is removed from a classroom are excluded from Phase 4 reports. An outsider or another faculty account receives no report data. CSV export fields are escaped against spreadsheet formula injection. Phase 4 adds no database tables and does not change Phase 1-3 learning or RAG records.


## Phase 5 academic intelligence, classroom doubts, and faculty support

Phase 5 adds four additive tables to the configured authentication database: `classroom_doubts`, `faculty_question_papers`, `quiz_question_topics`, and `faculty_intervention_actions`. Initialization uses `CREATE TABLE IF NOT EXISTS`; it does not rewrite the existing user, session, classroom, resource, announcement, activity, quiz-session, or quiz-attempt rows. New quiz questions may carry an optional topic label. Older attempts without topic labels can be classified in small batches from question wording, options, explanation, lecture title, and classroom subject. The AI classifier does not receive student correctness and cannot change saved scores; topic accuracy is calculated only from the server-graded `is_correct` values already stored with submitted quiz attempts.

Students who are currently enrolled can post a classroom question, optionally linked to a lecture currently shared with that classroom. The question, student display name, and faculty response are visible to the classroom faculty owner and currently enrolled classmates. Faculty can answer or resolve questions only in classrooms they own. Students cannot use the doubts feature to access private lecture content.

Faculty can generate question-paper drafts only from a lecture they own and have shared with the selected classroom. Drafts include questions and answer/marking guides, are stored as faculty-only records, and are not exposed to student endpoints. The generator uses the existing Quiz/Groq model route; it does not alter the existing student quiz generation path, retrieval settings, or model routing. Faculty should review each generated draft for accuracy, coverage, marks, and suitability before using it.

Weak-topic analytics group saved quiz responses by their existing topic label or a stored AI classification. A classroom topic is flagged only with at least three responses and accuracy below 70%; an individual student's topic is flagged only with at least two responses and accuracy below 60%. These are review indicators, not proof of mastery or inability. AI classification confidence is retained as metadata. Unclassified questions remain excluded from topic accuracy. Explicit unclassified outcomes are stored so an ambiguous legacy question cannot block later classification batches.

The Faculty Intervention System creates transparent review suggestions using current classroom data: average quiz percentage below 60% over at least two attempts, an individual topic below 60% over at least two responses, or no recorded shared-classroom learning activity for more than 14 days after the student has at least one recorded activity. The last signal is explicitly described as missing recent recorded activity, not attendance or proof of disengagement. Faculty controls follow-up status and notes; the suggestions do not automatically message, penalize, grade, or change a student's account.

Phase 5 API routes are scoped by role, classroom ownership, and current membership where applicable:

- `GET/POST /api/classrooms/{classroom_id}/doubts` – current students list/post classroom doubts.
- `GET /api/faculty/classrooms/{classroom_id}/doubts` and `PATCH /api/faculty/classrooms/{classroom_id}/doubts/{doubt_id}` – faculty review and response.
- `GET /api/faculty/classrooms/{classroom_id}/weak-topics` and `POST .../weak-topics/analyze` – topic outcomes and bounded AI classification of older unlabelled quiz questions.
- `POST /api/faculty/classrooms/{classroom_id}/question-papers`, `GET .../question-papers`, and `GET .../question-papers/{paper_id}` – create/list/open faculty-only question-paper drafts.
- `GET /api/faculty/classrooms/{classroom_id}/interventions` and `PATCH .../interventions/{student_user_id}/{reason_code}` – view suggestions and save faculty follow-up state.

All state-changing routes use the existing CSRF protection. See [`PHASE5_ACADEMIC_INTELLIGENCE.md`](PHASE5_ACADEMIC_INTELLIGENCE.md) for detailed usage, table descriptions, thresholds, model behavior, and regression coverage.
