import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import api
import auth_store


class TestDisplayNameStore(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "display-name.sqlite3"),
                "ADMIN_EMAIL": "",
                "ADMIN_PASSWORD": "",
            },
        )
        self.env_patch.start()
        self.addCleanup(self._cleanup)
        auth_store.init_auth_db()

    def _cleanup(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def test_update_trims_and_persists_name_in_existing_sessions(self):
        user = auth_store.create_user(
            "student@example.com", "Original Name", "long-password-123", "student"
        )
        token, _ = auth_store.create_session(user["id"])

        updated = auth_store.update_display_name(user["id"], "  New Display Name  ")

        self.assertEqual(updated["display_name"], "New Display Name")
        self.assertEqual(auth_store.get_session(token)["user"]["display_name"], "New Display Name")
        self.assertEqual(updated["email"], user["email"])
        self.assertEqual(updated["role"], user["role"])

    def test_update_rejects_blank_and_overlong_names(self):
        user = auth_store.create_user(
            "faculty@example.com", "Faculty Name", "long-password-123", "faculty"
        )
        with self.assertRaises(ValueError):
            auth_store.update_display_name(user["id"], "   ")
        with self.assertRaises(ValueError):
            auth_store.update_display_name(user["id"], "x" * 101)
        self.assertEqual(auth_store.authenticate_user("faculty@example.com", "long-password-123")["display_name"], "Faculty Name")


class TestDisplayNameApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AUTH_DB_PATH": str(Path(self.temp_dir.name) / "display-name-api.sqlite3"),
                "ADMIN_EMAIL": "",
                "ADMIN_PASSWORD": "",
                "SESSION_COOKIE_SECURE": "0",
            },
        )
        self.env_patch.start()
        self.client = TestClient(api.app)
        api.LOGIN_ATTEMPTS.clear()
        auth_store.init_auth_db()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.client.close()
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def sign_in_as(self, role):
        user = auth_store.create_user(
            f"{role}@example.com", f"{role.title()} User", "long-password-123", role
        )
        token, _csrf = auth_store.create_session(user["id"])
        self.client.cookies.set(api.SESSION_COOKIE, token)
        csrf_response = self.client.get("/api/auth/me")
        self.assertEqual(csrf_response.status_code, 200, csrf_response.text)
        return user, csrf_response.json()["csrf_token"]

    def test_every_account_role_can_update_its_own_display_name(self):
        for role in ("student", "faculty", "farmer", "admin"):
            with self.subTest(role=role):
                self.client.cookies.clear()
                user, csrf = self.sign_in_as(role)
                response = self.client.patch(
                    "/api/auth/profile",
                    json={"display_name": f"  Updated {role.title()}  "},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(response.status_code, 200, response.text)
                updated = response.json()["user"]
                self.assertEqual(updated["id"], user["id"])
                self.assertEqual(updated["display_name"], f"Updated {role.title()}")
                self.assertEqual(updated["role"], role)
                self.assertEqual(self.client.get("/api/auth/me").json()["user"]["display_name"], f"Updated {role.title()}")

    def test_profile_update_requires_csrf(self):
        self.sign_in_as("student")
        response = self.client.patch("/api/auth/profile", json={"display_name": "No CSRF"})
        self.assertEqual(response.status_code, 403)

    def test_profile_update_rejects_blank_and_overlong_names(self):
        self.client.cookies.clear()
        _user, csrf = self.sign_in_as("student")
        for value in ("   ", "x" * 101):
            response = self.client.patch(
                "/api/auth/profile",
                json={"display_name": value},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(response.status_code, 422, response.text)

    def test_profile_update_does_not_accept_a_target_user_id(self):
        self.client.cookies.clear()
        own_user, csrf = self.sign_in_as("student")
        other = auth_store.create_user(
            "other@example.com", "Other User", "long-password-456", "student"
        )
        response = self.client.patch(
            "/api/auth/profile",
            json={"display_name": "My Updated Name", "user_id": other["id"]},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(auth_store.authenticate_user("other@example.com", "long-password-456")["display_name"], "Other User")
        self.assertEqual(response.json()["user"]["id"], own_user["id"])


if __name__ == "__main__":
    unittest.main()
