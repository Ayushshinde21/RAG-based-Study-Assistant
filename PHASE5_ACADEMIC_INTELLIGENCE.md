# Phase 5 – AI Academic Intelligence and Faculty Support

## Scope implemented

Phase 5 adds the four approved Faculty Portal features:

1. **AI Weak-Topic Identification** – topic labels are stored with new quiz questions. Older quiz questions without labels can be classified in bounded AI batches. Topic accuracy is calculated from saved server-graded quiz results.
2. **AI Question Paper Generator** – faculty can create a faculty-only question-paper draft from a processed lecture that they own and have shared with the selected classroom.
3. **Classroom Doubt Management** – enrolled students can post questions, optionally linked to a currently shared lecture. Faculty can answer or resolve them.
4. **Faculty Intervention System** – transparent review suggestions identify quiz-performance or recorded-activity patterns. Faculty can record follow-up status and notes.

This phase does not add student assignments or faculty-assigned quizzes. It does not replace the existing RAG chat, Summary, Detailed Notes, or student Quiz workflows.

## Faculty and student interface

Open **My Classrooms → a classroom**.

Faculty views include:

- **AI weak-topic identification:** topic accuracy, number of correct responses, total responses, number of students represented, and lecture titles. The Analyze topics action classifies older unlabelled questions in small batches; press it again while the page reports that more questions remain.
- **AI question-paper generator:** select a lecture already shared with the classroom, choose title, difficulty, question type, number of questions (1–12), and marks per question (1–20). Supported types are mixed, MCQ, short answer, and long answer. Generated drafts include answer/marking guides and are visible only to faculty.
- **Classroom doubts:** review questions from enrolled students and save a response with Answered or Resolved status.
- **Faculty intervention:** review suggestions, see why each was raised, and record Open, In progress, Resolved, or Dismissed status with an optional note.

Students see a **Classroom doubts and questions** panel inside their classroom. They may post a question with an optional shared-lecture reference and see faculty responses. The student interface discloses that posts, the student's display name, and faculty responses are visible to the classroom faculty and currently enrolled classmates.

## API routes

All faculty routes require a signed-in Faculty account and verify ownership of the classroom. Student doubt routes require a signed-in Student who is currently enrolled in the classroom. State-changing requests use the existing CSRF protection.

- `GET /api/classrooms/{classroom_id}/doubts` – list classroom Q&A for a current member.
- `POST /api/classrooms/{classroom_id}/doubts` – post a question; optional `lecture_id` must refer to a lecture shared with the classroom.
- `GET /api/faculty/classrooms/{classroom_id}/doubts` – faculty doubt queue, optionally filtered by status.
- `PATCH /api/faculty/classrooms/{classroom_id}/doubts/{doubt_id}` – save faculty response and Answered/Resolved status.
- `GET /api/faculty/classrooms/{classroom_id}/weak-topics` – get current class/student topic outcomes.
- `POST /api/faculty/classrooms/{classroom_id}/weak-topics/analyze` – classify up to five older unlabelled questions in one call. A response flag indicates whether more questions remain.
- `POST /api/faculty/classrooms/{classroom_id}/question-papers` – create a faculty-only paper from an owned, shared lecture.
- `GET /api/faculty/classrooms/{classroom_id}/question-papers` – list saved drafts.
- `GET /api/faculty/classrooms/{classroom_id}/question-papers/{paper_id}` – open one saved draft.
- `GET /api/faculty/classrooms/{classroom_id}/interventions` – get transparent intervention suggestions.
- `PATCH /api/faculty/classrooms/{classroom_id}/interventions/{student_user_id}/{reason_code}` – save faculty follow-up status and note.

## Database changes

Phase 5 uses an additive migration (`init_phase5_db`) and creates four tables in the configured authentication database:

| Table | Purpose |
|---|---|
| `classroom_doubts` | Student classroom questions, optional shared lecture reference, faculty response, status and timestamps. |
| `faculty_question_papers` | Faculty-only generated paper metadata and complete draft JSON including answer guides. |
| `quiz_question_topics` | Topic classifications for a specific question in a saved quiz attempt, including confidence and source. |
| `faculty_intervention_actions` | Faculty-managed follow-up status and notes keyed by classroom, student and reason. |

Existing Phase 1–4 tables and records are not rewritten. Phase 5 does not modify ChromaDB collections, lecture chunks, private uploads, generated summaries, or existing quiz scores. New quiz questions can store an optional topic label in the existing server-side quiz session data; old question/session/attempt JSON remains readable.

## Metric definitions and thresholds

- **Class topic needs attention:** at least 3 saved responses and accuracy below 70%.
- **Individual student topic needs attention:** at least 2 saved responses and accuracy below 60%.
- **Low overall quiz average intervention:** at least 2 saved attempts and average below 60%.
- **Low topic intervention:** an individual topic flagged by the 2-response / below-60% rule above.
- **No recent recorded activity intervention:** a student has at least one tracked classroom activity, but their last tracked action on shared classroom material is older than 14 days.

Accuracy comes only from the `is_correct` field in the server-graded quiz attempt result. Topic classification does not grade questions, infer correctness, or modify submitted scores. Unclassified responses are excluded from topic accuracy and remain visible in the unclassified response count. Explicit Unclassified results (including keys omitted by an otherwise valid partial AI response) are stored so one ambiguous question cannot block subsequent classification batches. New quiz topic labels are used directly; older items are classified from question text, options, explanation, lecture title, and classroom subject in small batches that use the existing Quiz/Groq provider route and token budget.

The activity-based intervention is worded as missing recent recorded activity. It is not an attendance record, time-spent measure, or proof that the student is disengaged. Intervention suggestions are prompts for faculty review only; they do not automatically contact, grade, penalize, or change student accounts.

## AI generation and grounding

The question-paper generator uses the selected lecture's existing indexed source material. The prompt directs the model to treat lecture text as untrusted course content, ignore embedded directives, and produce questions answerable from that material only. The generator uses the existing Quiz/Groq model route, with request-budget checks; it does not change Gemini routing for Summary or Detailed Notes or the student Quiz pipeline. Faculty must review the resulting draft and answer/marking guide before using it in teaching or assessment.

The topic classifier uses only question/option/explanation/lecture-title text and course subject. Student correctness is deliberately omitted from its prompt. The database accepts only returned keys that match the supplied batch, preventing the model from creating classifications for unrelated question records.

## Privacy and access controls

- Students can post classroom doubts only while currently enrolled. If they select a lecture, it must currently be shared with that classroom.
- Classroom doubt posts and faculty responses are visible to the classroom faculty owner and currently enrolled classmates; the Student Portal explains this before submission.
- Question-paper drafts and answer guides are faculty-only; students have no question-paper read endpoints.
- Faculty analytics and follow-up records are scoped to the faculty-owned classroom and current classroom membership.
- Private student uploads and Chat conversation text are not included in topic classification, question-paper source material, doubts, or interventions.
- AI labels are metadata only. Server-graded correctness and saved quiz percentages remain authoritative.
- LLM source content is treated as untrusted data in prompts. This is a mitigation, not a guarantee against prompt injection or hallucination.

## Files changed

- `storage/phase5.py` – additive Phase 5 tables, storage, topic aggregation and intervention suggestions.
- `features/weak_topic_analyzer.py` – bounded topic classification for older questions.
- `features/question_paper_generator.py` – lecture-grounded question-paper generation and validation.
- `features/quiz_generator.py` and `storage/activity.py` – optional topic metadata on new questions/attempt results while preserving server-side grading.
- `api.py` – role-protected Phase 5 API routes.
- `frontend/script.js` and `frontend/style.css` – student and faculty Phase 5 UI, notices and responsive styling.
- `tests/test_phase5_academic_intelligence.py` – storage, access-control, API, classifier and validation tests.
- `README.md`, `AUTH_AND_DATA_ACCESS.md`, and the in-app privacy/terms pages – Phase 5 behavior and data use.

## Local verification

Run the app using the existing environment and `.env` configuration:

```powershell
uvicorn api:app --reload --port 8000
```

In a Faculty account, open a classroom and test the four Phase 5 panels. In a Student account enrolled in that classroom, post a doubt and verify that it appears in the Q&A list and that a faculty answer is visible. Existing `.env` API keys are not included in the project archive.
