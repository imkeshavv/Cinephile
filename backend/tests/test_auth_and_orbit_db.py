"""Tests for ORBIT Phase 2 & 3: DB migration, SQLAlchemy ORM, Admin/Guest auth, permissions, and WebSocket."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.orm import TitleORM, UserORM
from app.main import create_app


class OrbitAuthAndDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="production",
            auth_required=True,
            jwt_secret="test-orbit-secret-key-for-unit-tests",
            database_url=f"sqlite:///{(tmp_path / 'orbit_test.db').as_posix()}",
            exports_dir=tmp_path / "exports",
            backups_dir=tmp_path / "backups",
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unauthenticated_blocked_then_admin_and_guest_permissions(self):
        # 1. Unauthenticated requests to protected endpoints return 401
        r = self.client.get("/api/dashboard")
        self.assertEqual(r.status_code, 401)

        # 2. Setup admin
        st = self.client.get("/api/auth/status").json()
        self.assertFalse(st["admin_configured"])
        setup = self.client.post(
            "/api/auth/setup-admin",
            json={"username": "admin", "password": "orbit_secret_password", "display_name": "Boss"},
        )
        self.assertEqual(setup.status_code, 200)
        admin_token = setup.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 3. Admin can create a movie
        created = self.client.post(
            "/api/library/titles",
            headers=admin_headers,
            json={"media_type": "movie", "title": "Iron Man", "release_year": 2008, "official_runtime_minutes": 126, "status": "watched"},
        )
        self.assertEqual(created.status_code, 200)
        title_id = created.json()["title"]["id"]

        # 4. Guest login even with name 'Boss' or 'admin' gets strictly 'guest' role
        guest_res = self.client.post("/api/auth/guest", json={"name": "Boss"})
        self.assertEqual(guest_res.status_code, 200)
        self.assertEqual(guest_res.json()["role"], "guest")
        guest_headers = {"Authorization": f"Bearer {guest_res.json()['access_token']}"}

        # Guest CAN read public dashboard & library
        self.assertEqual(self.client.get("/api/dashboard", headers=guest_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/library/titles", headers=guest_headers).status_code, 200)

        # Guest CANNOT mutate anything or access ORBIT AI / voice / settings
        self.assertEqual(
            self.client.post("/api/library/titles", headers=guest_headers, json={"media_type": "movie", "title": "Hack"}).status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/library/titles/{title_id}", headers=guest_headers).status_code, 403)
        self.assertEqual(self.client.post("/api/agent/chat", headers=guest_headers, json={"message": "Yo ORBIT"}).status_code, 403)
        self.assertEqual(self.client.get("/api/voice/status", headers=guest_headers).status_code, 403)

    def test_orbit_websocket_lifecycle(self):
        setup = self.client.post(
            "/api/auth/setup-admin",
            json={"username": "admin", "password": "orbit_secret_password", "display_name": "Boss"},
        )
        token = setup.json()["access_token"]
        with self.client.websocket_connect(f"/ws/orbit?token={token}") as ws:
            msg = ws.receive_json()
            self.assertEqual(msg["type"], "orbit_status")
            ws.send_json({"action": "ping"})
            pong = ws.receive_json()
            self.assertEqual(pong["type"], "pong")
            ws.send_json({"action": "sleep"})
            sleep_msg = ws.receive_json()
            self.assertEqual(sleep_msg["payload"]["state"], "PAUSED")
            ws.send_json({"action": "close"})
