# Persistent Study History

This release adds account-owned history for generated study materials, Chat conversations, and quizzes.

## Student experience

- **Summary and Detailed Notes:** The current version for the lecture is reopened from the signed-in user's saved copy. Earlier versions remain in the Saved versions panel. A refresh creates a new version; it does not replace earlier saved versions.
- **Chat:** Completed question-and-answer turns are stored by account, lecture, and chat session. The History control lists previous conversations. Opening a conversation restores its saved messages and the recent turns used to hydrate the RAG memory window.
- **Quiz:** Generated quizzes are saved as server-side quiz sessions, with answer keys kept private on the server. The Quiz tab reopens the latest saved quiz for the current lecture version automatically. Previous quiz sessions and attempt scores remain available. Selecting **Generate new quiz** explicitly requests a fresh version.

## Storage and access control

- `saved_study_materials` stores per-user summary and detailed-note snapshots with source and content fingerprints. Identical saves are deduplicated; changed outputs are retained as separate versions.
- `study_chat_conversations` and `study_chat_turns` store completed chat exchanges, source references, and conversation metadata.
- Existing `student_quiz_sessions` and `student_quiz_attempts` store each user's quizzes, answer keys, and graded attempts. The session table gains additive `source_hash` and `question_count` columns so the current quiz can be recognized without changing existing attempts.
- Every history endpoint checks the signed-in user's lecture access and queries records using that user's account ID. One user's saved chats, notes, quiz sessions, and attempts are not visible to another user.
- Faculty classroom analytics continue to use activity events and quiz scores; personal chat text and saved personal notes are not exposed in those reports.
- History records have no automatic expiration in this feature. They remain in the configured application database until the account/database is removed or the data is deliberately deleted by a future retention-management feature.

## Existing generation behavior

The pre-existing shared generated-content cache remains in place. It avoids repeating the model call when the lecture source fingerprint has not changed. The new per-user history is an additional durable copy for personal access; it does not replace or rewrite the shared cache, lecture index, ChromaDB collection, or RAG retrieval pipeline.

## API routes

- `GET /api/lectures/{lecture_id}/saved-materials?kind=summary|detailed_notes`
- `GET /api/lectures/{lecture_id}/saved-materials/{material_id}`
- `GET /api/lectures/{lecture_id}/chat-history`
- `GET /api/lectures/{lecture_id}/chat-history/{session_id}`
- `GET /api/lectures/{lecture_id}/quiz-history`
- `GET /api/lectures/{lecture_id}/quiz-history/{quiz_id}`

The existing Chat stream persists a turn only after the answer completes. If the history database cannot be written, the client receives a visible warning instead of being told that the turn was saved.

## Database migration

On application startup, migrations add the three study-history tables and add the two quiz-session metadata columns/index if they are missing. Existing user/session records, quiz attempts, generated content, lecture indexes, and vector data are not rewritten. Keep the latest local `auth.sqlite3`, `study_content.sqlite3`, ChromaDB directory, and transcript data when upgrading an existing installation.
