# Phase 4 – Faculty Analytics & Student Progress Reports

## Scope implemented

Phase 4 adds the three approved features:

1. **Student Performance Dashboard** – a classroom roster performance table and an individual student detail view.
2. **Classroom Analytics** – class-level KPIs, active-student count (last 7 days), activity-event totals, quiz-attempt totals, mean quiz score, six-week weekly quiz trend, and quiz-score distribution.
3. **Student Progress Reports** – CSV exports for the current classroom roster and individual currently enrolled students.

## Faculty interface

Open **My Classrooms → a classroom**. The page now includes a Classroom Performance Overview below the existing classroom, resource, announcement, activity, and quiz sections. Faculty can open an individual student's report from the performance table. The report view includes the student's saved activity timeline and quiz history, and offers a CSV export. The class-level Export class report link downloads a roster-level CSV.

## API routes

All routes require an authenticated Faculty account and verify that the requesting faculty member owns the classroom.

- `GET /api/faculty/classrooms/{classroom_id}/analytics` – class overview, current roster metrics, score distribution, and weekly quiz trend.
- `GET /api/faculty/classrooms/{classroom_id}/students/{student_user_id}/performance` – individual student's performance, recent recorded activity, and saved quiz attempts.
- `GET /api/faculty/classrooms/{classroom_id}/reports/progress.csv` – classroom roster CSV.
- `GET /api/faculty/classrooms/{classroom_id}/students/{student_user_id}/report.csv` – individual student CSV.

The individual routes also verify current classroom membership. Requests for another faculty member's classroom or a student who is not currently enrolled return `404` rather than exposing the resource.

## Data sources and metric definitions

Phase 4 introduces **no new database tables**. It reads the existing `classroom_members`, `student_activity_events`, and `student_quiz_attempts` tables created by Phases 1 and 3.

- **Active in last 7 days:** distinct currently enrolled students with at least one tracked activity event in the last seven days.
- **Activity events:** saved tracked actions on shared classroom lectures, such as opening a lecture, accessing Summary or Detailed Notes, generating a quiz, and submitting a quiz.
- **Lectures accessed:** distinct shared lecture IDs with at least one tracked event. This is not a completion metric.
- **Average quiz score:** arithmetic mean of saved attempt percentages. The classroom mean is calculated across attempts by students currently enrolled in the classroom; a student mean is calculated across that student's attempts.
- **Latest quiz score:** percentage from the most recently saved attempt.
- **Weekly trend:** average score of quiz attempts grouped by the Monday-starting week of submission, for the current and previous five weeks.
- **Score distribution:** counts of attempts in the 0–49%, 50–69%, 70–84%, and 85–100% bands.

Students without activity or quiz attempts remain in the roster with zero counts and empty score values. Historical activity is limited to records collected by Phase 3; Phase 4 does not reconstruct past study events.

## Privacy and access controls

- Only the faculty owner can access their classroom analytics or exports.
- Individual student details are available only while that student is currently enrolled in the classroom.
- Private student uploads and Chat conversation text are not included.
- Activity counts do not measure time spent, attendance, task completion, or mastery.
- CSV values beginning with spreadsheet formula characters are prefixed to prevent formula execution in spreadsheet software.
- The endpoints are read-only and do not modify activity, quiz, lecture, or RAG records.

## Files changed

- `storage/analytics.py` – read-only aggregate queries and CSV generation.
- `api.py` – faculty analytics and report endpoints.
- `frontend/script.js` – faculty analytics dashboard and student report view.
- `frontend/style.css` – responsive analytics and report styles.
- `tests/test_phase4_analytics.py` – Phase 4 storage, access control, and export tests.
- `README.md`, `AUTH_AND_DATA_ACCESS.md`, and the in-app privacy/terms text – feature and data-use documentation.

## Database migration

No Phase 4 migration is needed. Phase 4 depends on the existing Phase 1 and Phase 3 tables and leaves the database schema unchanged.
