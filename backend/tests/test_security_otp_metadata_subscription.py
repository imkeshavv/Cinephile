"""Comprehensive tests for Cine2 security, role isolation, Email OTP, metadata refresh, and subscription."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class Cine2SecurityAndFeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            auth_required=True,
            jwt_secret="test-cine2-secret-key-0123456789",
            database_url=f"sqlite:///{(tmp_path / 'cine2_test.db').as_posix()}",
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
        self.admin_token = setup.json()["access_token"]
        self.admin_headers = {"Authorization": f"Bearer {self.admin_token}"}

    def tearDown(self):
        self.tmp.cleanup()

    def _register_user(self, username="newuser", email="newuser@example.com"):
        captured = {}

        def fake_send(to_email: str, otp_code: str):
            captured["email"] = to_email
            captured["otp"] = otp_code

        with patch.object(self.app.state.container.auth, "_send_verification_email", side_effect=fake_send):
            r1 = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": username,
                    "email": email,
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "display_name": "New User",
                },
            )
            self.assertEqual(r1.status_code, 200)
            body = r1.json()
            self.assertNotIn("dev_otp", body)
            self.assertEqual(captured["email"], email)

        r2 = self.client.post(
            "/api/auth/register/verify-otp",
            json={"email": email, "otp": captured["otp"]},
        )
        self.assertEqual(r2.status_code, 200)
        return r2.json()

    def test_01_new_user_gets_user_role_never_admin_and_cannot_access_admin_endpoints(self):
        reg = self._register_user()
        self.assertEqual(reg["role"], "user")
        self.assertFalse(reg["ai_access"])
        user_headers = {"Authorization": f"Bearer {reg['access_token']}"}

        me = self.client.get("/api/auth/me", headers=user_headers).json()
        self.assertEqual(me["role"], "user")
        self.assertFalse(me["ai_access"])
        self.assertEqual(me["subscription_status"], "inactive")

        # Admin endpoints must return 403 for normal users
        self.assertEqual(self.client.get("/api/admin/users", headers=user_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/auth/audit-logs", headers=user_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/settings/providers", headers=user_headers).status_code, 403)
        self.assertEqual(self.client.post("/api/settings/backup", headers=user_headers).status_code, 403)

        # Admin still has full access
        self.assertEqual(self.client.get("/api/admin/users", headers=self.admin_headers).status_code, 200)

    def test_02_free_user_blocked_from_orbit_then_unlocked_on_payment_and_blocked_on_expiry(self):
        reg = self._register_user("freeuser", "free@example.com")
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # Free user gets 402 on AI / Voice endpoints
        self.assertEqual(self.client.get("/api/voice/status", headers=headers).status_code, 402)
        self.assertEqual(
            self.client.post("/api/agent/chat", headers=headers, json={"message": "Hey Orbit"}).status_code,
            402,
        )

        # Activate subscription (test mode)
        sub = self.client.post("/api/subscription/subscribe", headers=headers)
        self.assertEqual(sub.status_code, 200)
        self.assertTrue(sub.json()["ai_access"])
        self.assertEqual(sub.json()["status"], "active")

        # Now Orbit is accessible
        self.assertEqual(self.client.get("/api/voice/status", headers=headers).status_code, 200)

        # Simulate expiration in DB
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        with self.app.state.container.db.transaction() as conn:
            self.app.state.container.db.execute(
                conn,
                "UPDATE users SET subscription_expires_at = ? WHERE username = ?",
                (past, "freeuser"),
            )
        sub_after = self.client.get("/api/subscription/me", headers=headers).json()
        self.assertFalse(sub_after["ai_access"])
        self.assertEqual(sub_after["status"], "expired")
        self.assertEqual(self.client.get("/api/voice/status", headers=headers).status_code, 402)

    def test_03_stripe_webhook_signature_verification(self):
        reg = self._register_user("payuser", "pay@example.com")
        uid = reg["user_id"]
        wh_secret = "whsec_test_secret_123"
        payload = json.dumps({
            "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_test_123", "payment_status": "paid", "client_reference_id": str(uid)}},
        }).encode("utf-8")
        ts = str(int(datetime.now(timezone.utc).timestamp()))
        sig = hmac.new(wh_secret.encode("utf-8"), f"{ts}.".encode("utf-8") + payload, hashlib.sha256).hexdigest()

        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": wh_secret}):
            bad = self.client.post("/api/subscription/webhook", content=payload, headers={"stripe-signature": f"t={ts},v1=bad"})
            self.assertEqual(bad.status_code, 403)

            good = self.client.post("/api/subscription/webhook", content=payload, headers={"stripe-signature": f"t={ts},v1={sig}"})
            self.assertEqual(good.status_code, 200)

        headers = {"Authorization": f"Bearer {reg['access_token']}"}
        sub = self.client.get("/api/subscription/me", headers=headers).json()
        self.assertTrue(sub["ai_access"])
        self.assertEqual(sub["payment_reference"], "cs_test_123")

    def test_04_login_otp_flow_and_rejection_of_invalid_or_expired_otp(self):
        self._register_user("otpuser", "otpuser@example.com")
        captured = {}

        def fake_send(to_email: str, otp_code: str):
            captured["otp"] = otp_code

        with patch.object(self.app.state.container.auth, "_send_verification_email", side_effect=fake_send):
            r1 = self.client.post("/api/auth/login/send-otp", json={"email": "otpuser@example.com"})
            self.assertEqual(r1.status_code, 200)
            self.assertNotIn("dev_otp", r1.json())

        # Invalid OTP rejected
        bad = self.client.post("/api/auth/login/verify-otp", json={"email": "otpuser@example.com", "otp": "000000"})
        self.assertEqual(bad.status_code, 403)

        # Valid OTP succeeds
        ok = self.client.post("/api/auth/login/verify-otp", json={"email": "otpuser@example.com", "otp": captured["otp"]})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["role"], "user")
        token = ok.json()["access_token"]

        # Reuse rejected
        reuse = self.client.post("/api/auth/login/verify-otp", json={"email": "otpuser@example.com", "otp": captured["otp"]})
        self.assertEqual(reuse.status_code, 400)

        # Logout revokes token
        self.assertEqual(self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code, 200)
        self.assertEqual(self.client.get("/api/dashboard", headers={"Authorization": f"Bearer {token}"}).status_code, 401)

    def test_05_metadata_refresh_no_500_and_invalid_id_returns_404(self):
        # Invalid title ID returns 404
        r404 = self.client.post("/api/library/titles/999999/refresh-metadata", headers=self.admin_headers)
        self.assertEqual(r404.status_code, 404)

        # Create a title and refresh metadata with mocked provider
        created = self.client.post(
            "/api/library/titles",
            headers=self.admin_headers,
            json={"media_type": "movie", "title": "Inception", "release_year": 2010},
        ).json()
        tid = created["title"]["id"]

        mock_search = {
            "provider": "tmdb",
            "available": True,
            "results": [{"provider": "tmdb", "external_id": "27205", "media_type": "movie", "title": "Inception", "release_year": 2010}],
        }
        mock_details = {
            "provider": "tmdb",
            "available": True,
            "data": {"media_type": "movie", "title": "Inception", "release_year": 2010, "official_runtime_minutes": 148, "overview": "Dream heist."},
        }
        with patch.object(self.app.state.container.metadata_provider, "search_all_providers", return_value=mock_search), \
             patch.object(self.app.state.container.metadata_provider, "fetch_candidate_details", return_value=mock_details):
            res = self.client.post(f"/api/library/titles/{tid}/refresh-metadata", headers=self.admin_headers)
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()["refreshed"])
            self.assertEqual(res.json()["title"]["official_runtime_minutes"], 148)
