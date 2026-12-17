import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import api
import auth_store
from storage import classrooms


class TestClassroomStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "classrooms.sqlite3"),
                "ADMIN_EMAIL": "",
                "ADMIN_PASSWORD": "",
            },
        )
        self.env_patch.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()
        self.faculty = auth_store.create_user(
            "faculty@example.com", "Faculty Member", "faculty-password-123", "faculty"
        )
        self.student = auth_store.create_user(
            "student@example.com", "Student Member", "student-password-123", "student"
        )

    def _cleanup(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_create_classroom_invite_join_and_member_listing(self):
        classroom = classrooms.create_classroom(
            self.faculty["id"],
            {
                "name": "Data Science Semester 3",
                "subject": "Data Structures",
                "department": "Data Science",
                "semester": "Semester 3",
                "academic_year": "2026-2027",
            },
        )
        invite = classrooms.create_invite(classroom["id"], self.faculty["id"], 30, 1)
        joined = classrooms.join_classroom_by_code(self.student["id"], invite["code"])
        joined_again = classrooms.join_classroom_by_code(self.student["id"], invite["code"])
        detail = classrooms.get_faculty_classroom_detail(classroom["id"], self.faculty["id"])
        with auth_store._connection() as conn:
            stored_hash = conn.execute(
                "SELECT code_hash FROM classroom_invites WHERE id=?", (invite["id"],)
            ).fetchone()["code_hash"]

        self.assertNotEqual(stored_hash, invite["code"])
        self.assertEqual(len(stored_hash), 64)
        self.assertFalse(joined["already_member"])
        self.assertTrue(joined_again["already_member"])
        self.assertEqual(len(detail["students"]), 1)
        self.assertEqual(detail["student_count"], 1)
        self.assertEqual(detail["invites"][0]["uses_count"], 1)
        self.assertEqual(classrooms.list_student_classrooms(self.student["id"])[0]["id"], classroom["id"])

    def test_invite_usage_limit_and_revocation_are_enforced(self):
        second_student = auth_store.create_user(
            "second@example.com", "Second Student", "second-password-123", "student"
        )
        classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Networks", "subject": "Computer Networks"}
        )
        one_use = classrooms.create_invite(classroom["id"], self.faculty["id"], 30, 1)
        classrooms.join_classroom_by_code(self.student["id"], one_use["code"])
        with self.assertRaisesRegex(ValueError, "usage limit"):
            classrooms.join_classroom_by_code(second_student["id"], one_use["code"])

        another = classrooms.create_invite(classroom["id"], self.faculty["id"], 30, 5)
        self.assertTrue(classrooms.revoke_invite(classroom["id"], another["id"], self.faculty["id"]))
        with self.assertRaisesRegex(ValueError, "revoked"):
            classrooms.join_classroom_by_code(second_student["id"], another["code"])

    def test_classroom_and_student_removal_are_scoped_to_owner(self):
        other_faculty = auth_store.create_user(
            "other-faculty@example.com", "Other Faculty", "other-faculty-123", "faculty"
        )
        classroom = classrooms.create_classroom(
            self.faculty["id"], {"name": "Machine Learning", "subject": "ML"}
        )
        invite = classrooms.create_invite(classroom["id"], self.faculty["id"])
        classrooms.join_classroom_by_code(self.student["id"], invite["code"])

        self.assertIsNone(classrooms.get_faculty_classroom(classroom["id"], other_faculty["id"]))
        self.assertFalse(classrooms.remove_student(classroom["id"], self.student["id"], other_faculty["id"]))
        self.assertTrue(classrooms.remove_student(classroom["id"], self.student["id"], self.faculty["id"]))
        self.assertEqual(classrooms.list_student_classrooms(self.student["id"]), [])


class TestClassroomApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "classroom-api.sqlite3"),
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

    def signup(self, client, email, name, role, classroom_code=None):
        payload = {
            "email": email,
            "display_name": name,
            "password": "a-strong-password-2026",
            "role": role,
        }
        if classroom_code:
            payload["classroom_code"] = classroom_code
        return client.post("/api/auth/register", json=payload)

    def test_faculty_create_invite_and_student_signup_enrollment(self):
        faculty_client = self.client()
        faculty_signup = self.signup(faculty_client, "faculty@example.com", "Faculty", "faculty")
        self.assertEqual(faculty_signup.status_code, 200, faculty_signup.text)
        faculty_csrf = faculty_signup.json()["csrf_token"]

        created = faculty_client.post(
            "/api/faculty/classrooms",
            json={"name": "Data Science Sem 3", "subject": "Data Structures", "semester": "Semester 3"},
            headers={"X-CSRF-Token": faculty_csrf},
        )
        self.assertEqual(created.status_code, 200, created.text)
        classroom_id = created.json()["id"]

        invite_response = faculty_client.post(
            f"/api/faculty/classrooms/{classroom_id}/invites",
            json={"expires_in_days": 30, "max_uses": 10},
            headers={"X-CSRF-Token": faculty_csrf},
        )
        self.assertEqual(invite_response.status_code, 200, invite_response.text)
        invite_code = invite_response.json()["code"]
        self.assertTrue(invite_code.startswith("CSD-"))

        student_client = self.client()
        student_signup = self.signup(
            student_client, "student@example.com", "Student", "student", invite_code
        )
        self.assertEqual(student_signup.status_code, 200, student_signup.text)
        self.assertEqual(student_signup.json()["classroom"]["classroom_id"], classroom_id)

        faculty_detail = faculty_client.get(f"/api/faculty/classrooms/{classroom_id}")
        self.assertEqual(faculty_detail.status_code, 200, faculty_detail.text)
        self.assertEqual(len(faculty_detail.json()["students"]), 1)
        self.assertEqual(faculty_detail.json()["students"][0]["email"], "student@example.com")
        student_classrooms = student_client.get("/api/classrooms")
        self.assertEqual(len(student_classrooms.json()), 1)
        self.assertNotIn("students", student_classrooms.json()[0])

    def test_student_can_join_later_and_other_roles_are_blocked(self):
        faculty_client = self.client()
        faculty_signup = self.signup(faculty_client, "faculty2@example.com", "Faculty Two", "faculty")
        csrf = faculty_signup.json()["csrf_token"]
        classroom = faculty_client.post(
            "/api/faculty/classrooms",
            json={"name": "Computer Networks", "subject": "CN"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        invite = faculty_client.post(
            f"/api/faculty/classrooms/{classroom['id']}/invites",
            json={},
            headers={"X-CSRF-Token": csrf},
        ).json()

        student_client = self.client()
        signup = self.signup(student_client, "student2@example.com", "Student Two", "student")
        student_csrf = signup.json()["csrf_token"]
        join = student_client.post(
            "/api/classrooms/join", json={"code": invite["code"]},
            headers={"X-CSRF-Token": student_csrf},
        )
        self.assertEqual(join.status_code, 200, join.text)

        self.assertEqual(student_client.post(
            "/api/faculty/classrooms", json={"name": "Forbidden", "subject": "X"},
            headers={"X-CSRF-Token": student_csrf},
        ).status_code, 403)
        self.assertEqual(student_client.get(
            f"/api/faculty/classrooms/{classroom['id']}"
        ).status_code, 403)

    def test_faculty_cannot_access_another_facultys_classroom(self):
        faculty_one = self.client()
        faculty_two = self.client()
        first = self.signup(faculty_one, "faculty-one@example.com", "Faculty One", "faculty")
        second = self.signup(faculty_two, "faculty-two@example.com", "Faculty Two", "faculty")
        classroom = faculty_one.post(
            "/api/faculty/classrooms",
            json={"name": "Private Classroom", "subject": "Private Subject"},
            headers={"X-CSRF-Token": first.json()["csrf_token"]},
        ).json()
        response = faculty_two.get(f"/api/faculty/classrooms/{classroom['id']}")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(faculty_two.get("/api/classrooms").json(), [])

    def test_faculty_classroom_mutations_keep_existing_csrf_protection(self):
        faculty_client = self.client()
        signup = self.signup(faculty_client, "csrf-faculty@example.com", "CSRF Faculty", "faculty")
        self.assertEqual(signup.status_code, 200)
        response = faculty_client.post(
            "/api/faculty/classrooms",
            json={"name": "No CSRF", "subject": "Security"},
        )
        self.assertEqual(response.status_code, 403)

    def test_invalid_code_does_not_create_student_account(self):
        client = self.client()
        response = self.signup(client, "invalid-code@example.com", "No Join", "student", "CSD-INVALID-CODE")
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(auth_store.get_user_by_email("invalid-code@example.com"))


if __name__ == "__main__":
    unittest.main()
