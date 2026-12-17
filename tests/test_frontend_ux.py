import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (PROJECT_ROOT / "frontend" / "script.js").read_text(encoding="utf-8")
INDEX = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
STYLES = (PROJECT_ROOT / "frontend" / "style.css").read_text(encoding="utf-8")




class TestFrontendAuthentication(unittest.TestCase):
    def test_registration_offers_student_and_faculty_only(self):
        self.assertIn(
            '<option value="student">Student</option><option value="faculty">Faculty</option>',
            SCRIPT,
        )
        self.assertNotIn('<option value="farmer">', SCRIPT)

class TestFrontendClassrooms(unittest.TestCase):
    def test_student_and_faculty_have_classroom_navigation(self):
        self.assertIn('data-r="classrooms"', INDEX)
        self.assertIn('classrooms: signedIn && ["student", "faculty"].includes(currentUser.role)', SCRIPT)

    def test_signup_supports_optional_student_invitation_code(self):
        self.assertIn('name="classroom_code"', SCRIPT)
        self.assertIn('payload.classroom_code = classroomCode', SCRIPT)
        self.assertIn('payload.role === "student"', SCRIPT)

    def test_faculty_and_student_classroom_workflows_are_present(self):
        self.assertIn('async function viewFacultyClassrooms()', SCRIPT)
        self.assertIn('async function viewFacultyClassroomDetail(classroomId', SCRIPT)
        self.assertIn('async function viewStudentClassrooms()', SCRIPT)
        self.assertIn('data-remove-student', SCRIPT)
        self.assertIn('data-revoke-invite', SCRIPT)


class TestFrontendUploadExperience(unittest.TestCase):
    def test_media_documents_and_reference_drop_targets_exist(self):
        self.assertIn('data-drop-target="media"', SCRIPT)
        self.assertIn('data-drop-target="documents"', SCRIPT)
        self.assertIn('data-drop-target="references"', SCRIPT)

    def test_drop_handler_uses_file_transfer_and_change_event(self):
        self.assertIn("const assignDroppedFiles = (input, files)", SCRIPT)
        self.assertIn("new DataTransfer()", SCRIPT)
        self.assertIn('new Event("change", { bubbles: true })', SCRIPT)

    def test_dropped_media_and_documents_are_validated(self):
        self.assertIn('new Set(["mp4", "mkv", "avi", "mov", "webm", "mp3", "wav", "m4a", "ogg", "flac"])', SCRIPT)
        self.assertIn('new Set(["pdf", "docx", "pptx", "txt", "md"])', SCRIPT)

    def test_upload_progress_is_accessible(self):
        self.assertIn('role="progressbar"', SCRIPT)
        self.assertIn('aria-valuemin="0"', SCRIPT)
        self.assertIn('aria-valuemax="100"', SCRIPT)
        self.assertIn('setAttribute("aria-valuenow"', SCRIPT)
        self.assertIn('setAttribute("aria-busy"', SCRIPT)


class TestFrontendChatExperience(unittest.TestCase):
    def test_source_passages_can_be_copied(self):
        self.assertIn('class="source-copy-button" data-copy-source=', SCRIPT)
        self.assertIn('closest("[data-copy-source]")', SCRIPT)
        self.assertIn('"Source passage copied"', SCRIPT)

    def test_question_character_counter_is_present_and_updated(self):
        self.assertIn('id="questionCounter"', SCRIPT)
        self.assertIn("const updateQuestionCounter = () =>", SCRIPT)
        self.assertIn("${input.value.length} / 2000", SCRIPT)

    def test_workspace_tabs_support_keyboard_navigation(self):
        self.assertIn('role="tabpanel" tabindex="0"', SCRIPT)
        self.assertIn('aria-controls="tab"', SCRIPT)
        self.assertIn('event.key === "ArrowRight"', SCRIPT)
        self.assertIn('event.key === "ArrowLeft"', SCRIPT)
        self.assertIn('event.key === "Home"', SCRIPT)
        self.assertIn('event.key === "End"', SCRIPT)

    def test_focus_and_drag_states_have_visible_styles(self):
        self.assertIn('[data-drop-target].is-dragover', STYLES)
        self.assertIn('.source-copy-button:focus-visible', STYLES)
        self.assertIn('@media (prefers-reduced-motion: reduce)', STYLES)


class TestLocalGenerationNetworking(unittest.TestCase):
    def test_live_server_frontend_uses_local_fastapi_port(self):
        self.assertIn('["5500"]', SCRIPT)
        self.assertIn(':8000`', SCRIPT)

    def test_generation_polling_retries_transient_local_api_failures(self):
        self.assertIn('error.status = res.status', SCRIPT)
        self.assertIn('statusFailures >= 60', SCRIPT)
        self.assertIn('startGenerationJobWithRetry', SCRIPT)


class TestFrontendPhase3ActivityAndQuiz(unittest.TestCase):
    def test_faculty_activity_and_quiz_attempt_panels_exist(self):
        self.assertIn('Student learning activity', SCRIPT)
        self.assertIn('Quiz attempts', SCRIPT)
        self.assertIn('/faculty/classrooms/${encodeURIComponent(classroomId)}/activity', SCRIPT)

    def test_student_activity_disclosure_explains_scope(self):
        self.assertIn('your faculty can see when you open the lecture', SCRIPT)
        self.assertIn('Private uploads and Chat conversation text are not included', SCRIPT)

    def test_quiz_submission_uses_server_grading_endpoint(self):
        self.assertIn('/quiz/attempts', SCRIPT)
        self.assertIn('Saving and checking your answers', SCRIPT)
        self.assertIn('Result saved.', SCRIPT)


class TestFrontendPhase4Analytics(unittest.TestCase):
    def test_faculty_analytics_and_csv_progress_reports_are_present(self):
        root = Path(__file__).resolve().parents[1]
        script = (root / "frontend" / "script.js").read_text(encoding="utf-8")
        self.assertIn("classroom-analytics", script)
        self.assertIn("data-open-student-performance", script)
        self.assertIn("/students/${studentId}/performance", script)
        self.assertIn("/reports/progress.csv", script)
        self.assertIn("/students/${studentId}/report.csv", script)
        self.assertIn("Export class report", script)


class TestFrontendPhase5AcademicIntelligence(unittest.TestCase):
    def test_faculty_academic_intelligence_panels_and_actions_exist(self):
        self.assertIn("AI weak-topic identification", SCRIPT)
        self.assertIn("AI question paper generator", SCRIPT)
        self.assertIn("Classroom doubts and questions", SCRIPT)
        self.assertIn("Faculty intervention", SCRIPT)
        self.assertIn("/weak-topics/analyze", SCRIPT)
        self.assertIn("/question-papers", SCRIPT)
        self.assertIn("/interventions", SCRIPT)
        self.assertIn("could not be reliably assigned to a topic", SCRIPT)

    def test_student_doubt_visibility_and_privacy_disclosure_exist(self):
        self.assertIn("currently enrolled classmates", SCRIPT)
        self.assertIn("student-classroom-doubt-form", SCRIPT)
        self.assertIn("AI topic classification groups quiz questions", SCRIPT)
        self.assertIn("Private uploads and Chat conversation text are not included", SCRIPT)

    def test_phase5_legal_text_describes_shared_questions_and_faculty_only_papers(self):
        self.assertIn("Classroom doubt posts are visible to the faculty member and currently enrolled classmates", SCRIPT)
        self.assertIn("drafts and answer guides are faculty-only", SCRIPT)
        self.assertIn("Last reviewed: 10 December 2026", SCRIPT)


class TestFrontendDisplayNameEditing(unittest.TestCase):
    def test_account_settings_allow_editing_display_name(self):
        self.assertIn('id="display-name-form"', SCRIPT)
        self.assertIn('id="display-name-input"', SCRIPT)
        self.assertIn('send("PATCH", "/auth/profile", { display_name })', SCRIPT)
        self.assertIn("currentUser = result.user", SCRIPT)
        self.assertIn("settings: signedIn,", SCRIPT)

    def test_legacy_farmer_can_open_settings_for_profile_editing(self):
        self.assertIn('page !== "farms" && page !== "settings"', SCRIPT)


if __name__ == "__main__":
    unittest.main()
