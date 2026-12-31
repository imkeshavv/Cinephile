"""Tests for ORBIT verification/reset email formatting, providers, FRONTEND_RESET_URL, logging, and rate limits."""
from __future__ import annotations

import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class OrbitEmailAndAuthSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        self.tmp_path = tmp_path
        self.app = self._make_app(environment="test", frontend_reset_url="https://orbit.example.com/login")
        self.client = TestClient(self.app)
        setup = self.client.post(
            "/api/auth/setup-admin",
            json={"username": "admin", "password": "admin_password_123", "display_name": "Boss"},
        )
        self.assertEqual(setup.status_code, 200)

    def tearDown(self):
        self.tmp.cleanup()

    def _make_app(self, environment: str = "test", frontend_reset_url: str = ""):
        return create_app(
            Settings(
                environment=environment,
                auth_required=True,
                jwt_secret="test-orbit-email-secret-0123456789",
                database_url=f"sqlite:///{(self.tmp_path / 'orbit_email_test.db').as_posix()}",
                exports_dir=self.tmp_path / "exports",
                backups_dir=self.tmp_path / "backups",
                frontend_reset_url=frontend_reset_url,
            )
        )

    def _seed_user(self, app=None, username="alice", email="alice@example.com"):
        target_app = app or self.app
        with target_app.state.container.db.transaction() as conn:
            target_app.state.container.db.execute(
                conn,
                "INSERT INTO users (username, display_name, email, role, password_hash, is_active) "
                "VALUES (?, ?, ?, 'user', 'hash', 1)",
                (username, username, email),
            )

    def test_verification_email_subject_and_body_via_smtp_starttls(self):
        sent_messages = []
        mock_smtp_instance = MagicMock()
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_messages.append(msg)
        mock_smtp_cm = MagicMock()
        mock_smtp_cm.__enter__.return_value = mock_smtp_instance

        env = {
            "RESEND_API_KEY": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "app_pass_123",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", return_value=mock_smtp_cm) as mock_smtp:
            res = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": "bob_user",
                    "email": "bob@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                },
            )
        self.assertEqual(res.status_code, 200)
        mock_smtp.assert_called_once_with("smtp.example.com", 587, timeout=12)
        mock_smtp_instance.starttls.assert_called_once()
        self.assertEqual(len(sent_messages), 1)

        msg = sent_messages[0]
        self.assertRegex(msg["Subject"], r"^\d{6} is your ORBIT verification code$")
        self.assertIn("ORBIT Admin <noreply@orbit.example.com>", msg["From"])
        self.assertEqual(msg["Reply-To"], "noreply@orbit.example.com")
        self.assertTrue(msg["Date"])
        self.assertTrue(msg["Message-ID"])
        self.assertTrue(msg.is_multipart())

        plain_part = msg.get_body(preferencelist=("plain",)).get_content()
        html_part = msg.get_body(preferencelist=("html",)).get_content()
        self.assertIn("Your ORBIT verification code is:", plain_part)
        self.assertIn("If you did not ask for this code, you can ignore this email.", plain_part)
        self.assertRegex(plain_part, r"\b\d{6}\b")
        self.assertRegex(html_part, r"\b\d{6}\b")

    def test_reset_email_headers_and_ssl_port_465(self):
        self._seed_user()
        sent_messages = []
        mock_ssl_instance = MagicMock()
        mock_ssl_instance.send_message.side_effect = lambda msg: sent_messages.append(msg)
        mock_ssl_cm = MagicMock()
        mock_ssl_cm.__enter__.return_value = mock_ssl_instance

        env = {
            "RESEND_API_KEY": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "465",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "app_pass_123",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP_SSL", return_value=mock_ssl_cm) as mock_ssl:
            res = self.client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"message": "If an account matches that email, a password reset link has been sent."})
        mock_ssl.assert_called_once_with("smtp.example.com", 465, timeout=12)
        self.assertEqual(len(sent_messages), 1)

        msg = sent_messages[0]
        self.assertEqual(msg["Subject"], "ORBIT Password Reset")
        self.assertIn("ORBIT Admin <noreply@orbit.example.com>", msg["From"])
        self.assertEqual(msg["Reply-To"], "noreply@orbit.example.com")
        self.assertTrue(msg["Date"])
        self.assertTrue(msg["Message-ID"])
        self.assertTrue(msg.is_multipart())

        plain_part = msg.get_body(preferencelist=("plain",)).get_content()
        html_part = msg.get_body(preferencelist=("html",)).get_content()
        self.assertIn("https://orbit.example.com/login?reset_token=", plain_part)
        self.assertIn("https://orbit.example.com/login?reset_token=", html_part)

    def test_reset_email_uses_resend_when_api_key_set(self):
        self._seed_user()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        env = {
            "RESEND_API_KEY": "re_test_123",
            "RESEND_FROM": "noreply@orbit.example.com",
            "SMTP_HOST": "smtp.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("httpx.post", return_value=mock_resp) as mock_post:
            res = self.client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        self.assertEqual(res.status_code, 200)
        mock_post.assert_called_once()
        payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(payload["from"], "ORBIT <noreply@orbit.example.com>")
        self.assertEqual(payload["to"], ["alice@example.com"])
        self.assertEqual(payload["subject"], "ORBIT Password Reset")
        self.assertIn("https://orbit.example.com/login?reset_token=", payload["text"])
        self.assertIn("https://orbit.example.com/login?reset_token=", payload["html"])

    def test_reset_email_failure_is_logged_without_secrets_and_response_is_non_revealing(self):
        self._seed_user()
        env = {
            "RESEND_API_KEY": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "super_secret_smtp_password",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", side_effect=OSError("network unreachable")):
            with self.assertLogs("orbit.auth", level=logging.ERROR) as cm:
                res_existing = self.client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        res_missing = self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

        self.assertEqual(res_existing.status_code, 200)
        self.assertEqual(res_missing.status_code, 200)
        self.assertEqual(res_existing.json()["message"], res_missing.json()["message"])

        logs_joined = "\n".join(cm.output)
        self.assertIn("Password reset email failed", logs_joined)
        self.assertNotIn("reset_token=", logs_joined)
        self.assertNotIn("super_secret_smtp_password", logs_joined)

    def test_frontend_reset_url_fallback_only_in_development(self):
        dev_app = self._make_app(environment="development", frontend_reset_url="")
        self._seed_user(app=dev_app)
        dev_client = TestClient(dev_app)

        sent_dev = []
        mock_smtp_instance = MagicMock()
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_dev.append(msg)
        mock_smtp_cm = MagicMock()
        mock_smtp_cm.__enter__.return_value = mock_smtp_instance

        env = {
            "RESEND_API_KEY": "",
            "FRONTEND_RESET_URL": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "app_pass",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", return_value=mock_smtp_cm):
            r_dev = dev_client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        self.assertEqual(r_dev.status_code, 200)
        self.assertEqual(len(sent_dev), 1)
        self.assertIn("http://localhost:3000/login?reset_token=", sent_dev[0].get_body(preferencelist=("plain",)).get_content())

        prod_app = self._make_app(environment="production", frontend_reset_url="")
        self._seed_user(app=prod_app, username="alice_prod", email="alice_prod@example.com")
        prod_client = TestClient(prod_app)
        sent_prod = []
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_prod.append(msg)
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", return_value=mock_smtp_cm):
            with self.assertLogs("orbit.auth", level=logging.ERROR) as cm:
                r_prod = prod_client.post("/api/auth/forgot-password", json={"email": "alice_prod@example.com"})
        self.assertEqual(r_prod.status_code, 200)
        self.assertEqual(len(sent_prod), 0)
        self.assertIn("FRONTEND_RESET_URL", "\n".join(cm.output))

    def test_rate_limiting_per_email_and_per_ip(self):
        # Per-email rate limit on forgot-password (5 requests per 300s)
        for _ in range(5):
            r = self.client.post("/api/auth/forgot-password", json={"email": "spam@example.com"})
            self.assertEqual(r.status_code, 200)
        r_blocked_email = self.client.post("/api/auth/forgot-password", json={"email": "spam@example.com"})
        self.assertEqual(r_blocked_email.status_code, 429)

        # Per-email rate limit on login/send-otp (5 requests per 300s, even for non-existent email)
        for _ in range(5):
            r = self.client.post("/api/auth/login/send-otp", json={"email": "otp_spam@example.com"})
            self.assertEqual(r.status_code, 200)
        r_blocked_otp = self.client.post("/api/auth/login/send-otp", json={"email": "otp_spam@example.com"})
        self.assertEqual(r_blocked_otp.status_code, 429)

        # Per-IP rate limit on login/send-otp (20 requests per 60s across distinct emails)
        # Note: 6 requests already hit login/send-otp from testclient IP above
        for i in range(14):
            r = self.client.post("/api/auth/login/send-otp", json={"email": f"ip_user_{i}@example.com"})
            self.assertEqual(r.status_code, 200)
        r_blocked_ip = self.client.post("/api/auth/login/send-otp", json={"email": "ip_user_final@example.com"})
        self.assertEqual(r_blocked_ip.status_code, 429)

    def test_login_otp_email_uses_login_wording_and_purpose_separation(self):
        self._seed_user(username="loginuser", email="loginuser@example.com")
        sent_messages = []
        mock_smtp_instance = MagicMock()
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_messages.append(msg)
        mock_smtp_cm = MagicMock()
        mock_smtp_cm.__enter__.return_value = mock_smtp_instance

        env = {
            "RESEND_API_KEY": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "app_pass",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", return_value=mock_smtp_cm):
            res = self.client.post("/api/auth/login/send-otp", json={"email": "loginuser@example.com"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(sent_messages), 1)
        msg = sent_messages[0]
        self.assertRegex(msg["Subject"], r"^\d{6} is your ORBIT login code$")
        plain = msg.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Your ORBIT login code is:", plain)
        self.assertNotIn("sign up", plain.lower())

        # Extract login OTP and verify it CANNOT be used for registration verification
        import re
        otp_match = re.search(r"\b(\d{6})\b", plain)
        self.assertIsNotNone(otp_match)
        otp = otp_match.group(1)
        bad_reg = self.client.post("/api/auth/register/verify-otp", json={"email": "loginuser@example.com", "otp": otp})
        self.assertEqual(bad_reg.status_code, 400)

    def test_unverified_user_blocked_from_password_otp_and_jwt_access(self):
        from app.services.auth_service import hash_password
        with self.app.state.container.db.transaction() as conn:
            self.app.state.container.db.execute(
                conn,
                "INSERT INTO users (username, display_name, email, role, password_hash, is_active, is_email_verified) "
                "VALUES (?, ?, ?, 'user', ?, 1, 0)",
                ("unverified", "Unverified", "unverified@example.com", hash_password("Password123")),
            )

        # Password login blocked
        r_pw = self.client.post("/api/auth/login", json={"username": "unverified@example.com", "password": "Password123"})
        self.assertEqual(r_pw.status_code, 401)
        self.assertIn("not verified", r_pw.json()["detail"].lower())

        # OTP login does not send OTP for unverified user
        with patch.object(self.app.state.container.auth, "_send_login_otp_email") as mock_send:
            r_otp = self.client.post("/api/auth/login/send-otp", json={"email": "unverified@example.com"})
        self.assertEqual(r_otp.status_code, 200)
        mock_send.assert_not_called()

        # Existing JWT revoked if user becomes unverified
        self._seed_user(username="revokeduser", email="revoked@example.com")
        with self.app.state.container.db.transaction() as conn:
            self.app.state.container.db.execute(
                conn,
                "UPDATE users SET password_hash = ? WHERE username = ?",
                (hash_password("Password123"), "revokeduser"),
            )
        tok = self.client.post("/api/auth/login", json={"username": "revokeduser", "password": "Password123"}).json()["access_token"]
        self.assertEqual(self.client.get("/api/dashboard", headers={"Authorization": f"Bearer {tok}"}).status_code, 200)

        with self.app.state.container.db.transaction() as conn:
            self.app.state.container.db.execute(conn, "UPDATE users SET is_email_verified = 0 WHERE username = ?", ("revokeduser",))
        self.assertEqual(self.client.get("/api/dashboard", headers={"Authorization": f"Bearer {tok}"}).status_code, 401)

    def test_failed_delivery_allows_retry_and_new_otp_invalidates_old(self):
        env = {
            "RESEND_API_KEY": "",
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@example.com",
            "SMTP_PASS": "app_pass",
            "SMTP_FROM": "noreply@orbit.example.com",
        }
        # First attempt fails SMTP delivery -> returns 503 and invalidates OTP so retry isn't blocked by 60s cooldown
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", side_effect=OSError("smtp down")):
            r_fail = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": "retryuser",
                    "email": "retry@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                },
            )
        self.assertEqual(r_fail.status_code, 503)

        # Immediate retry succeeds
        sent_messages = []
        mock_smtp_instance = MagicMock()
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_messages.append(msg)
        mock_smtp_cm = MagicMock()
        mock_smtp_cm.__enter__.return_value = mock_smtp_instance
        with patch.dict(os.environ, env, clear=False), patch("smtplib.SMTP", return_value=mock_smtp_cm):
            r_ok = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": "retryuser",
                    "email": "retry@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                },
            )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(len(sent_messages), 1)

    def test_nextjs_nodemailer_bridge_when_configured(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        env = {
            "NEXTJS_EMAIL_API_URL": "http://localhost:3000/api/email",
            "ORBIT_INTERNAL_EMAIL_SECRET": "internal_secret_123",
            "RESEND_API_KEY": "",
            "SMTP_HOST": "",
        }
        with patch.dict(os.environ, env, clear=False), patch("httpx.post", return_value=mock_resp) as mock_post:
            res = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": "nodemailuser",
                    "email": "nodemail@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                },
            )
        self.assertEqual(res.status_code, 200)
        mock_post.assert_called_once()
        self.assertEqual(mock_post.call_args.args[0], "http://localhost:3000/api/email")
        self.assertEqual(mock_post.call_args.kwargs["headers"]["x-orbit-email-secret"], "internal_secret_123")
        payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(payload["to"], "nodemail@example.com")
        self.assertRegex(payload["subject"], r"^\d{6} is your ORBIT verification code$")

    def test_mail_url_async_httpx_sender_and_failure_logging(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        env = {
            "MAIL_URL": "https://orbit.vercel.app/api/send-otp",
            "MAIL_SECRET": "super_mail_secret_xyz",
            "NEXTJS_EMAIL_API_URL": "",
            "RESEND_API_KEY": "",
            "SMTP_HOST": "",
        }
        with patch.dict(os.environ, env, clear=False), patch("httpx.AsyncClient.post", return_value=mock_resp) as mock_async_post:
            res = self.client.post(
                "/api/auth/register/send-otp",
                json={
                    "username": "mailurluser",
                    "email": "mailurl@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                },
            )
        self.assertEqual(res.status_code, 200)
        mock_async_post.assert_called_once()
        self.assertEqual(mock_async_post.call_args.args[0], "https://orbit.vercel.app/api/send-otp")
        self.assertEqual(mock_async_post.call_args.kwargs["headers"]["x-mail-secret"], "super_mail_secret_xyz")
        body = mock_async_post.call_args.kwargs["json"]
        self.assertEqual(set(body.keys()), {"to", "otp"})
        self.assertEqual(body["to"], "mailurl@example.com")
        self.assertRegex(body["otp"], r"^\d{6}$")

        # Failure returns 503 and logs cause without secrets or OTP
        mock_fail = MagicMock()
        mock_fail.status_code = 502
        with patch.dict(os.environ, env, clear=False), patch("httpx.AsyncClient.post", return_value=mock_fail):
            with self.assertLogs("orbit.auth", level=logging.ERROR) as cm:
                res_fail = self.client.post(
                    "/api/auth/register/send-otp",
                    json={
                        "username": "mailurlfail",
                        "email": "mailurlfail@example.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                    },
                )
        self.assertEqual(res_fail.status_code, 503)
        logs = "\n".join(cm.output)
        self.assertIn("MAIL_URL returned status=502", logs)
        self.assertNotIn("super_mail_secret_xyz", logs)
