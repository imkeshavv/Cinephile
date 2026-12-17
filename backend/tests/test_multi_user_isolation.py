"""Multi-user personal library data isolation tests."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class MultiUserDataIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            auth_required=True,
            jwt_secret="test-isolation-secret-key-0123456789",
            database_url=f"sqlite:///{(tmp_path / 'isolation_test.db').as_posix()}",
            exports_dir=tmp_path / "exports",
            backups_dir=tmp_path / "backups",
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        setup = self.client.post(
            "/api/auth/setup-admin",
            json={"username": "keshav", "password": "admin_password_123", "display_name": "Boss"},
        )
        self.assertEqual(setup.status_code, 200)
        self.admin_headers = {"Authorization": f"Bearer {setup.json()['access_token']}"}

    def tearDown(self):
        self.tmp.cleanup()

    def _register_and_login(self, username: str, email: str) -> tuple[int, dict[str, str]]:
        captured = {}

        def fake_send(to_email: str, otp_code: str):
            captured["otp"] = otp_code

        with patch.object(self.app.state.container.auth, "_send_verification_email", side_effect=fake_send):
            r1 = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": username,
                    "email": email,
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "display_name": username,
                },
            )
            self.assertEqual(r1.status_code, 200)

        r2 = self.client.post(
            "/api/auth/register/verify-otp",
            json={"email": email, "otp": captured["otp"]},
        )
        self.assertEqual(r2.status_code, 200)
        data = r2.json()
        return data["user_id"], {"Authorization": f"Bearer {data['access_token']}"}

    def test_complete_multi_user_library_and_history_isolation(self):
        # 1. Admin adds a movie
        adm_add = self.client.post(
            "/api/library/titles",
            headers=self.admin_headers,
            json={"media_type": "movie", "title": "Admin Movie", "release_year": 2020, "status": "watched", "is_favorite": True},
        )
        self.assertEqual(adm_add.status_code, 200)
        admin_title_id = adm_add.json()["title"]["id"]

        # 2. User A registers -> empty personal library
        user_a_id, headers_a = self._register_and_login("usera", "usera@example.com")
        lib_a0 = self.client.get("/api/library/titles", headers=headers_a).json()
        self.assertEqual(lib_a0["total"], 0)
        self.assertEqual(lib_a0["items"], [])
        dash_a0 = self.client.get("/api/dashboard", headers=headers_a).json()
        self.assertEqual(dash_a0["recently_added"], [])
        self.assertEqual(dash_a0["kpis"]["total_movies_watched"], 0)

        # 3. User A adds a movie -> only User A sees it
        add_a = self.client.post(
            "/api/library/titles",
            headers=headers_a,
            json={"media_type": "movie", "title": "User A Movie", "release_year": 2021, "status": "watched", "in_watchlist": True},
        )
        self.assertEqual(add_a.status_code, 200)
        title_a_id = add_a.json()["title"]["id"]

        # User A can also add the same canonical title ("Admin Movie") independently to User A's own library
        add_a_same = self.client.post(
            "/api/library/titles",
            headers=headers_a,
            json={"media_type": "movie", "title": "Admin Movie", "release_year": 2020, "status": "watchlist"},
        )
        self.assertEqual(add_a_same.status_code, 200)
        self.assertTrue(add_a_same.json()["created"])

        # 4. User B registers -> empty personal library
        user_b_id, headers_b = self._register_and_login("userb", "userb@example.com")
        lib_b0 = self.client.get("/api/library/titles", headers=headers_b).json()
        self.assertEqual(lib_b0["total"], 0)

        # 5. User B adds a different movie -> only User B sees it
        add_b = self.client.post(
            "/api/library/titles",
            headers=headers_b,
            json={"media_type": "movie", "title": "User B Movie", "release_year": 2022, "status": "watched"},
        )
        self.assertEqual(add_b.status_code, 200)
        title_b_id = add_b.json()["title"]["id"]

        # 6 & 7. Watched movies isolated per user
        watched_a = self.client.get("/api/library/titles?status=watched", headers=headers_a).json()
        watched_b = self.client.get("/api/library/titles?status=watched", headers=headers_b).json()
        self.assertEqual([t["title"] for t in watched_a["items"]], ["User A Movie"])
        self.assertEqual([t["title"] for t in watched_b["items"]], ["User B Movie"])

        # 8. User B requests Admin's or User A's title ID -> denied (404)
        self.assertEqual(self.client.get(f"/api/library/titles/{admin_title_id}", headers=headers_b).status_code, 404)
        self.assertEqual(self.client.get(f"/api/library/titles/{title_a_id}", headers=headers_b).status_code, 404)

        # 9. User B modifies/deletes/rates/refreshes User A's title -> denied (404)
        self.assertEqual(
            self.client.patch(f"/api/library/titles/{title_a_id}", headers=headers_b, json={"status": "dropped"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/api/library/titles/{title_a_id}", headers=headers_b).status_code,
            404,
        )
        self.assertEqual(
            self.client.put(f"/api/library/titles/{title_a_id}/rating", headers=headers_b, json={"rating": 1.0}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/api/library/titles/{title_a_id}/refresh-metadata", headers=headers_b).status_code,
            404,
        )

        # 10. Admin library is completely preserved and isolated from User A and User B
        adm_lib = self.client.get("/api/library/titles", headers=self.admin_headers).json()
        self.assertEqual([t["title"] for t in adm_lib["items"]], ["Admin Movie"])
        self.assertEqual(adm_lib["items"][0]["status"], "watched")

        # 11. Admin can explicitly inspect User A's library via admin endpoint, while User B cannot
        self.assertEqual(self.client.get(f"/api/admin/users/{user_a_id}/library", headers=headers_b).status_code, 403)
        insp = self.client.get(f"/api/admin/users/{user_a_id}/library", headers=self.admin_headers)
        self.assertEqual(insp.status_code, 200)
        self.assertEqual(insp.json()["total"], 2)
