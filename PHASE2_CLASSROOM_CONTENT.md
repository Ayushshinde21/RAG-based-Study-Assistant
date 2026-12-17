# Phase 2 — Shared classroom resources and announcements

Phase 2 builds on the Phase 1 classroom and enrollment tables. It adds shared access to faculty-owned, already-processed lectures and a classroom announcement feed. It does not copy files, create a second vector index, or change the existing RAG retrieval and generation pipeline.

## Included capabilities

- Faculty can share one of their own processed lectures with a classroom they own.
- Students enrolled in that classroom can see its shared resources and open them in the existing Chat, Summary, Detailed Notes, and Quiz workspace.
- Faculty can unshare a resource.
- A student loses shared-lecture access immediately when the resource is unshared or the student is removed from the classroom.
- Faculty can publish, edit, pin, and delete classroom announcements.
- Enrolled students can view announcements for their classrooms.
- A student who is not enrolled cannot view the classroom's resources or announcements.

## Shared-resource model

`classroom_resources` stores a reference to an existing lecture ID, along with the classroom ID and faculty owner. The existing lecture and vector-store records remain owned by the faculty account. The resource row is not a new upload, not a duplicate lecture, and not a new Chroma collection.

Students see shared resources on the classroom detail page. The API also includes currently accessible shared lectures in the student's workspace lookup so the existing RAG UI can open them. Shared items are marked as `is_shared_classroom_resource` in the lecture-list response and are omitted from the student's personal **My Lectures** list.

The API permits students to read and use shared lectures only while a matching active classroom membership and resource record exist. It does not grant students rename or delete permissions. Those endpoints use the separate owner-only lecture access check. Faculty can only share an existing lecture if its `owner_user_id` matches the faculty account and they own the destination classroom.

## Announcements

`classroom_announcements` stores a plain-text title and message, a pinned flag, timestamps, and the classroom/faculty owner. The frontend HTML-escapes announcement text before rendering it and preserves line breaks with CSS. Faculty can create, edit, pin/unpin, and delete their own classroom announcements.

## Database migration

Application initialization creates two new tables in the configured authentication database:

- `classroom_resources`
- `classroom_announcements`

The migration is additive and idempotent (`CREATE TABLE IF NOT EXISTS` and indexes). It does not alter Phase 1 user, session, classroom, membership, or invitation tables, nor does it rewrite lecture registry, transcript, ChromaDB, PostgreSQL/pgvector, or generated-content data.

SQLite and PostgreSQL authentication database backends are supported.

## API endpoints

| Method | Endpoint | Access |
|---|---|---|
| POST | `/api/faculty/classrooms/{classroom_id}/resources` | Owning faculty; must own the lecture |
| DELETE | `/api/faculty/classrooms/{classroom_id}/resources/{resource_id}` | Owning faculty |
| POST | `/api/faculty/classrooms/{classroom_id}/announcements` | Owning faculty |
| PATCH | `/api/faculty/classrooms/{classroom_id}/announcements/{announcement_id}` | Owning faculty |
| DELETE | `/api/faculty/classrooms/{classroom_id}/announcements/{announcement_id}` | Owning faculty |
| GET | `/api/classrooms/{classroom_id}` | Enrolled student |
| GET | `/api/faculty/classrooms/{classroom_id}` | Owning faculty; includes resources and announcements |
| GET | `/api/lectures` | Own lectures; for students, also currently shared classroom lectures |

Existing `/api/lectures/{lecture_id}/chat`, `/summary`, `/detailed-notes`, `/quiz`, and background-generation endpoints continue to power shared resources after the additional membership check. Rename and delete remain owner-only. State-changing classroom endpoints retain the existing CSRF protection.

## Scope boundaries and protection of existing features

- Personal student uploads and private study materials remain private.
- Faculty can only share lectures they own.
- Student access to a shared lecture is read/use access through existing RAG tools, not ownership transfer.
- A student cannot rename or delete a faculty lecture.
- Faculty cannot share another faculty member's lecture.
- Existing lecture upload, transcription, retrieval, summary, notes, chat, quiz, model routing, and generation-job logic are not rewritten.
- When a faculty-owned lecture is deleted through the existing lecture-delete endpoint, classroom resource references to it are removed.

## Verification

Run the focused tests:

```bash
python -m unittest tests.test_classroom_content tests.test_classrooms tests.test_auth_store tests.test_access_control tests.test_frontend_ux -v
```

Run the full project suite using:

```bash
python run_tests.py
```

Some existing RAG tests import LangChain components and require all packages in `requirements.txt` to be installed in the active environment.
