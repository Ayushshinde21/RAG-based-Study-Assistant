# Phase 1 — Faculty classrooms and student enrollment

Phase 1 adds a classroom-management layer around the existing student/faculty study application. It does not modify the RAG retrieval pipeline, lecture ownership rules, chat, Summary, Detailed Notes, or Quiz generation.

## Included capabilities

- Faculty can create classrooms with a name, subject, department, semester, and academic year.
- Faculty can create invitation codes with a configurable expiry (1–365 days) and maximum successful uses (1–5,000). Defaults are 30 days and 100 uses.
- Faculty can see the student roster for classrooms they own, including name, email, and enrollment date.
- Faculty can revoke an invitation code and remove a student from their own classroom.
- Students can join during signup with an optional code or later from **My Classrooms**. Students can join multiple classrooms.
- Students can view the classrooms to which they are enrolled. They cannot view the roster or manage invitation codes.

## Invitation-code behavior

- Codes are generated with cryptographically secure randomness.
- Only a SHA-256 hash is stored in `classroom_invites`; the code is returned in the create-invite response so it can be copied once.
- The same student joining the same classroom again is treated as an idempotent operation and does not consume another invite use.
- Codes are rejected if malformed, revoked, expired, or exhausted.
- A code is an enrollment credential. Faculty should share it only with intended students.

## Database migration

On application import, `auth_store.init_auth_db()` calls the additive `init_classroom_db()` initializer. It creates three new tables in the configured authentication database:

- `classrooms`
- `classroom_members`
- `classroom_invites`

The initializer uses `CREATE TABLE IF NOT EXISTS` and adds indexes only. It does not rewrite existing user, session, farm, lecture, transcript, vector, or generated-content records. Both the existing SQLite auth database and configured PostgreSQL auth backend are supported by the storage layer.

## API endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | `/api/classrooms` | Student or faculty; returns only the caller's memberships/classrooms |
| POST | `/api/classrooms/join` | Student |
| POST | `/api/faculty/classrooms` | Faculty |
| GET | `/api/faculty/classrooms/{classroom_id}` | Owning faculty member |
| POST | `/api/faculty/classrooms/{classroom_id}/invites` | Owning faculty member |
| DELETE | `/api/faculty/classrooms/{classroom_id}/invites/{invite_id}` | Owning faculty member |
| DELETE | `/api/faculty/classrooms/{classroom_id}/students/{student_user_id}` | Owning faculty member |

State-changing authenticated endpoints retain the existing CSRF requirement. API role and ownership checks are authoritative; hiding frontend navigation is not treated as access control.

## Scope boundaries

Phase 1 does not include shared lecture resources, activity tracking, performance analytics, assignments, assigned quizzes, or AI academic intelligence. A student's classroom membership does not grant faculty access to that student's private lectures or chat history. Shared resources and analytics will be implemented in later phases with their own explicit access controls.

## Verification

The Phase 1 test module covers classroom creation, secure invitation generation, joining during signup, joining later, idempotent membership, invite-use limits, revocation, roster visibility, ownership isolation, and forbidden-role access. Run:

```bash
python -m unittest tests.test_classrooms tests.test_auth_store tests.test_access_control tests.test_frontend_ux -v
```

The full project suite can be run with `python run_tests.py`. Some existing RAG tests require the LangChain dependencies in `requirements.txt`; they cannot be imported when those dependencies are absent from the current Python environment.
