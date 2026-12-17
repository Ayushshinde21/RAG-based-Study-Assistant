import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException
from fastapi.testclient import TestClient

import api
import auth_store
from storage import classroom_content
from storage import classrooms


class TestClassroomContentStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "classroom-content.sqlite3"),
                "ADMIN_EMAIL": "",
                "ADMIN_PASSWORD": "",
            },
        )
        self.env_patch.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.faculty = auth_store.create_user(
            "owner@example.com", "Owner Faculty", "faculty-password-123", "faculty"
        )
        self.student = auth_store.create_user(
            "member@example.com", "Member Student", "student-password-123", "student"
        )
        self.other_student = auth_store.create_user(
            "outsider@example.com", "Outside Student", "student-password-123", "student"
        )
        self.classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Data Science", "subject": "RAG"}
        )
        invite = classrooms.create_invite(self.classroom["id"], self.faculty["id"])
        classrooms.join_classroom_by_code(self.student["id"], invite["code"])

    def _cleanup(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_resource_membership_and_unshare_access(self):
        lecture = {
            "id": "faculty-lecture-1", "title": "RAG Fundamentals",
            "content_type": "lecture", "num_chunks": 12,
        }
        resource = classroom_content.add_classroom_resource(
            self.classroom["id"], self.faculty["id"], lecture
        )
        self.assertEqual(resource["lecture_id"], lecture["id"])
        self.assertTrue(classroom_content.student_has_shared_lecture_access(
            self.student["id"], lecture["id"], self.faculty["id"]
        ))
        self.assertFalse(classroom_content.student_has_shared_lecture_access(
            self.other_student["id"], lecture["id"], self.faculty["id"]
        ))
        self.assertTrue(classroom_content.remove_classroom_resource(
            self.classroom["id"], resource["id"], self.faculty["id"]
        ))
        self.assertFalse(classroom_content.student_has_shared_lecture_access(
            self.student["id"], lecture["id"], self.faculty["id"]
        ))

    def test_announcement_crud_and_student_scope(self):
        announcement = classroom_content.create_announcement(
            self.classroom["id"], self.faculty["id"],
            "Lecture uploaded", "Please review the lecture.", True,
        )
        student_items = classroom_content.list_student_announcements(
            self.student["id"], self.classroom["id"]
        )
        self.assertEqual(len(student_items), 1)
        self.assertEqual(student_items[0]["title"], "Lecture uploaded")
        self.assertEqual(student_items[0]["body"], "Please review the lecture.")
        updated = classroom_content.update_announcement(
            self.classroom["id"], announcement["id"], self.faculty["id"],
            "Updated title", "Updated message", False,
        )
        self.assertEqual(updated["title"], "Updated title")
        self.assertTrue(classroom_content.delete_announcement(
            self.classroom["id"], announcement["id"], self.faculty["id"]
        ))
        self.assertEqual(classroom_content.list_student_announcements(
            self.student["id"], self.classroom["id"]
        ), [])

    def test_outsider_cannot_read_classroom_content(self):
        self.assertIsNone(classroom_content.list_student_classroom_resources(
            self.other_student["id"], self.classroom["id"]
        ))
        self.assertIsNone(classroom_content.list_student_announcements(
            self.other_student["id"], self.classroom["id"]
        ))


class TestClassroomContentApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "classroom-content-api.sqlite3"),
                "ADMIN_EMAIL": "",
                "ADMIN_PASSWORD": "",
                "SESSION_COOKIE_SECURE": "0",
            },
        )
        self.env_patch.start()
        self.addCleanup(self._cleanup)
        api.LOGIN_ATTEMPTS.clear()
        auth_store.init_auth_db()
        self.clients = []

    def _cleanup(self):
        for client in self.clients:
            client.close()
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def client(self):
        client = TestClient(api.app)
        self.clients.append(client)
        return client

    def signup(self, client, email, name, role):
        response = client.post("/api/auth/register", json={
            "email": email, "display_name": name,
            "password": "a-strong-password-2026", "role": role,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def mock_vector_store(self, lecture):
        import core
        module = types.ModuleType("core.vector_store")
        module.get_lecture = lambda lecture_id: lecture if lecture_id == lecture["id"] else None
        module.list_lectures = lambda: [lecture]
        module.delete_lecture = lambda lecture_id: False
        module.rename_lecture = lambda lecture_id, title: False
        return mock.patch.dict(sys.modules, {"core.vector_store": module}), mock.patch.object(
            core, "vector_store", module, create=True
        )

    def test_faculty_can_share_owned_lecture_and_student_can_open_it(self):
        faculty_client = self.client()
        faculty = self.signup(faculty_client, "faculty@example.com", "Faculty", "faculty")
        csrf = faculty["csrf_token"]
        classroom = faculty_client.post(
            "/api/faculty/classrooms",
            json={"name": "AI Class", "subject": "AI"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        invite = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/invites",
            json={}, headers={"X-CSRF-Token": csrf},
        ).json()
        student_client = self.client()
        student = self.signup(student_client, "student@example.com", "Student", "student")
        student_client.post(
            "/api/classrooms/join", json={"code": invite["code"]},
            headers={"X-CSRF-Token": student["csrf_token"]},
        )

        lecture = {
            "id": "faculty-lecture-abc", "title": "RAG Fundamentals",
            "collection_name": "lecture_collection", "num_chunks": 12,
            "transcript_path": None, "owner_user_id": faculty["user"]["id"],
            "content_type": "document", "source_files": [], "created_at": "2026-12-08T00:00:00+00:00",
        }
        with mock.patch.object(api, "require_owned_lecture_access", return_value=lecture):
            shared = faculty_client.post(
                f"/api/faculty/classrooms/{classroom['id']}/resources",
                json={"lecture_id": lecture["id"]},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(shared.status_code, 200, shared.text)

        vector_store_patches = self.mock_vector_store(lecture)
        with vector_store_patches[0], vector_store_patches[1]:
            detail = student_client.get(f"/api/classrooms/{classroom['id']}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["resources"][0]["lecture_id"], lecture["id"])
            self.assertEqual(student_client.get("/api/lectures").status_code, 200)
            self.assertEqual(student_client.get("/api/lectures").json()[0]["id"], lecture["id"])
            self.assertEqual(api.require_lecture_access(lecture["id"], {
                "id": student["user"]["id"], "role": "student"
            })["id"], lecture["id"])
            rename_attempt = student_client.patch(
                f"/api/lectures/{lecture['id']}", json={"title": "Student renamed"},
                headers={"X-CSRF-Token": student["csrf_token"]},
            )
            delete_attempt = student_client.delete(
                f"/api/lectures/{lecture['id']}",
                headers={"X-CSRF-Token": student["csrf_token"]},
            )
            self.assertEqual(rename_attempt.status_code, 404)
            self.assertEqual(delete_attempt.status_code, 404)

        denied_student = self.client()
        outsider = self.signup(denied_student, "outsider@example.com", "Outsider", "student")
        vector_store_patches = self.mock_vector_store(lecture)
        with vector_store_patches[0], vector_store_patches[1]:
            with self.assertRaises(HTTPException) as raised:
                api.require_lecture_access(lecture["id"], {
                    "id": outsider["user"]["id"], "role": "student"
                })
            self.assertEqual(raised.exception.status_code, 404)

    def test_unsharing_immediately_revokes_student_lecture_access(self):
        faculty_client = self.client()
        faculty = self.signup(faculty_client, "faculty2@example.com", "Faculty 2", "faculty")
        csrf = faculty["csrf_token"]
        classroom = faculty_client.post(
            "/api/faculty/classrooms", json={"name": "Networks", "subject": "CN"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        invite = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/invites", json={},
            headers={"X-CSRF-Token": csrf},
        ).json()
        student_client = self.client()
        student = self.signup(student_client, "student2@example.com", "Student 2", "student")
        student_client.post("/api/classrooms/join", json={"code": invite["code"]},
                            headers={"X-CSRF-Token": student["csrf_token"]})
        lecture = {"id": "faculty-lecture-def", "title": "Networks", "owner_user_id": faculty["user"]["id"],
                   "num_chunks": 4, "content_type": "lecture"}
        with mock.patch.object(api, "require_owned_lecture_access", return_value=lecture):
            shared = faculty_client.post(
                f"/api/faculty/classrooms/{classroom['id']}/resources",
                json={"lecture_id": lecture["id"]}, headers={"X-CSRF-Token": csrf},
            ).json()
        removed = faculty_client.delete(
            f"/api/faculty/classrooms/{classroom['id']}/resources/{shared['id']}",
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        vector_store_patches = self.mock_vector_store(lecture)
        with vector_store_patches[0], vector_store_patches[1]:
            with self.assertRaises(HTTPException):
                api.require_lecture_access(lecture["id"], {
                    "id": student["user"]["id"], "role": "student"
                })

    def test_announcements_are_role_and_classroom_scoped(self):
        faculty_client = self.client()
        faculty = self.signup(faculty_client, "faculty3@example.com", "Faculty 3", "faculty")
        csrf = faculty["csrf_token"]
        classroom = faculty_client.post(
            "/api/faculty/classrooms", json={"name": "ML", "subject": "Machine Learning"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        response = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/announcements",
            json={"title": "New notes", "body": "Review chapter one.", "is_pinned": True},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200, response.text)

        student_client = self.client()
        student = self.signup(student_client, "student3@example.com", "Student 3", "student")
        invite = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/invites", json={},
            headers={"X-CSRF-Token": csrf},
        ).json()
        student_client.post("/api/classrooms/join", json={"code": invite["code"]},
                            headers={"X-CSRF-Token": student["csrf_token"]})
        detail = student_client.get(f"/api/classrooms/{classroom['id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["announcements"][0]["title"], "New notes")

        outsider_client = self.client()
        self.signup(outsider_client, "student4@example.com", "Student 4", "student")
        self.assertEqual(outsider_client.get(f"/api/classrooms/{classroom['id']}").status_code, 404)


class TestClassroomContentFrontend(unittest.TestCase):
    def test_faculty_can_share_materials_and_manage_announcements(self):
        script = (Path(__file__).resolve().parents[1] / "frontend" / "script.js").read_text(encoding="utf-8")
        self.assertIn('id="classroom-resource-form"', script)
        self.assertIn('id="classroom-announcement-form"', script)
        self.assertIn('data-unshare-resource', script)
        self.assertIn('data-edit-announcement', script)
        self.assertIn('data-delete-announcement', script)
        self.assertIn('/faculty/classrooms/${encodeURIComponent(classroomId)}/resources', script)
        self.assertIn('/faculty/classrooms/${encodeURIComponent(classroomId)}/announcements', script)

    def test_students_get_shared_materials_and_announcement_feed(self):
        script = (Path(__file__).resolve().parents[1] / "frontend" / "script.js").read_text(encoding="utf-8")
        self.assertIn('async function viewStudentClassroomDetail(classroomId)', script)
        self.assertIn('Shared learning materials', script)
        self.assertIn('Announcements', script)
        self.assertIn('Open study space', script)

    def test_shared_resources_are_not_listed_as_personal_lectures(self):
        script = (Path(__file__).resolve().parents[1] / "frontend" / "script.js").read_text(encoding="utf-8")
        self.assertIn('const personalLectures = () => lectures.filter((lecture) => !lecture.is_shared_classroom_resource)', script)
        self.assertIn('personalLectures().length', script)


if __name__ == "__main__":
    unittest.main()
