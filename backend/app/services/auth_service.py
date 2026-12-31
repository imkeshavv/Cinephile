"""Authentication, authorization (Admin & Guest), and security audit service for ORBIT."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any

logger = logging.getLogger("orbit.auth")

from app.config import Settings
from app.db.database import DatabaseManager
from app.services.rate_limiter import RateLimiter


class RateLimitError(Exception):
    """Raised when per-email or per-action rate limits are exceeded."""


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"pbkdf2_sha256$200000${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        algo, iters_s, salt, hex_digest = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), hex_digest)
    except Exception:
        return False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode((val + pad).encode("ascii"))


class AuthService:
    """Single-administrator authentication + read-only named guest sessions."""

    def __init__(self, db: DatabaseManager, settings: Settings, rate_limiter: RateLimiter | None = None):
        self.db = db
        self.settings = settings
        self.rate_limiter = rate_limiter or RateLimiter()
        # Ephemeral secret fallback if ORBIT_JWT_SECRET is not set in .env
        self._secret = (
            settings.jwt_secret
            or os.getenv("ORBIT_JWT_SECRET", "")
            or self._load_or_create_local_secret()
        ).encode("utf-8")
        self._revoked_token_hashes: set[str] = set()
        self._admin_configured: bool = False
        self._bootstrap_admin()

    def _load_or_create_local_secret(self) -> str:
        if self.db.is_sqlite and self.db.sqlite_path and self.db.sqlite_path != ":memory:":
            secret_file = self.settings.backups_dir.parent / ".orbit_jwt_secret"
            secret_file.parent.mkdir(parents=True, exist_ok=True)
            if secret_file.is_file():
                val = secret_file.read_text(encoding="utf-8").strip()
                if val:
                    return val
            val = secrets.token_urlsafe(48)
            secret_file.write_text(val, encoding="utf-8")
            return val
        return secrets.token_urlsafe(48)

    def _bootstrap_admin(self) -> None:
        env_pw = os.getenv("ORBIT_ADMIN_PASSWORD", "").strip()
        with self.db.transaction() as conn:
            admin = self.db.fetchone(
                conn, "SELECT id, username, password_hash FROM users WHERE role = 'admin' ORDER BY id ASC LIMIT 1"
            )
            if admin and env_pw and not admin.get("password_hash"):
                self.db.execute(
                    conn,
                    "UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
                    (hash_password(env_pw), admin["id"]),
                )

    def is_admin_configured(self) -> bool:
        if self._admin_configured:
            return True
        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT id, password_hash FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1",
            )
            configured = bool(row and row.get("password_hash"))
            if configured:
                self._admin_configured = True
            return configured

    def setup_admin(self, username: str, password: str, display_name: str = "Boss") -> dict[str, Any]:
        if len(password) < 6:
            raise ValueError("Administrator password must be at least 6 characters.")
        with self.db.transaction() as conn:
            existing = self.db.fetchone(
                conn,
                "SELECT id, password_hash FROM users WHERE role = 'admin' ORDER BY id ASC LIMIT 1",
            )
            if existing and existing.get("password_hash"):
                raise ValueError("Administrator account is already configured.")
            pw_hash = hash_password(password)
            if existing:
                self.db.execute(
                    conn,
                    "UPDATE users SET username = ?, display_name = ?, password_hash = ?, role = 'admin', updated_at = datetime('now') WHERE id = ?",
                    (username.strip(), display_name.strip() or "Boss", pw_hash, existing["id"]),
                )
                uid = existing["id"]
            else:
                uid = self.db.insert_returning_id(
                    conn,
                    "INSERT INTO users (username, display_name, role, password_hash) VALUES (?, ?, 'admin', ?)",
                    (username.strip(), display_name.strip() or "Boss", pw_hash),
                )
        token = self._issue_token({"sub": str(uid), "role": "admin", "display_name": display_name.strip() or "Boss"})
        self._admin_configured = True
        self.log_audit(uid, "admin", display_name.strip() or "Boss", "admin_setup")
        return {"access_token": token, "token_type": "bearer", "role": "admin", "display_name": display_name.strip() or "Boss"}

    def login_admin(self, username: str, password: str, ip_address: str | None = None) -> dict[str, Any]:
        """Log in either an administrator or a normal registered user with username/email + password only."""
        ident = username.strip()
        with self.db.transaction() as conn:
            user = self.db.fetchone(
                conn,
                "SELECT id, username, display_name, email, role, password_hash, is_active, is_email_verified, subscription_status, subscription_expires_at "
                "FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email,'')) = LOWER(?)",
                (ident, ident),
            )
            if not user or not user.get("is_active"):
                self.log_audit(None, "anonymous", username, "login_failed", ip_address=ip_address)
                raise PermissionError("Invalid credentials.")
            if not verify_password(password, user.get("password_hash")):
                self.log_audit(user["id"], "anonymous", username, "login_failed", ip_address=ip_address)
                raise PermissionError("Invalid credentials.")
            if not int(user.get("is_email_verified") or 0):
                self.log_audit(user["id"], "anonymous", username, "login_unverified_blocked", ip_address=ip_address)
                raise PermissionError("Email address is not verified. Please verify your email before logging in.")
            uid = int(user["id"])
            role = user.get("role") or "user"
            display_name = user["display_name"] or user["username"]
            ai_access = self._compute_ai_access(role, user.get("subscription_status"), user.get("subscription_expires_at"))
        token = self._issue_token({"sub": str(uid), "role": role, "display_name": display_name})
        self.log_audit(uid, role, display_name, "login_success", ip_address=ip_address)
        return {
            "access_token": token,
            "token_type": "bearer",
            "role": role,
            "display_name": display_name,
            "user_id": uid,
            "ai_access": ai_access,
            "subscription_status": "active" if role == "admin" else (user.get("subscription_status") or "inactive"),
        }

    @staticmethod
    def _compute_ai_access(role: str, sub_status: str | None, expires_at: str | None) -> bool:
        if role == "admin":
            return True
        if role != "user":
            return False
        if (sub_status or "").lower() not in ("active", "cancelled"):
            return False
        if not expires_at:
            return False
        try:
            exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            return exp_dt > datetime.now(timezone.utc)
        except Exception:
            return False

    def has_ai_access(self, user_id: int | None, role: str | None) -> bool:
        if role == "admin":
            return True
        if role != "user" or not user_id:
            return False
        with self.db.transaction() as conn:
            u = self.db.fetchone(
                conn,
                "SELECT role, is_active, subscription_status, subscription_expires_at FROM users WHERE id = ?",
                (user_id,),
            )
            if not u or not u.get("is_active"):
                return False
            return self._compute_ai_access(u.get("role") or "user", u.get("subscription_status"), u.get("subscription_expires_at"))

    def send_registration_otp(
        self,
        username: str,
        email: str,
        password: str,
        confirm_password: str,
        display_name: str | None = None,
        ip_address: str | None = None,
    ) -> dict[str, Any]:
        """Validate registration fields, enforce 60s cooldown, and send a 6-digit email verification OTP."""
        uname = username.strip()
        em = email.strip().lower()
        self._check_email_rate_limit(em, "register_otp")
        if len(uname) < 3 or not re.match(r"^[a-zA-Z0-9_.-]+$", uname):
            raise ValueError("Username must be at least 3 characters (letters, numbers, _, ., -).")
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", em):
            raise ValueError("Please enter a valid email address.")
        if password != confirm_password:
            raise ValueError("Passwords do not match.")
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            raise ValueError("Password must be at least 8 characters and include both letters and numbers.")

        pw_hash = hash_password(password)
        dname = (display_name or uname).strip()[:60]
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        expires_iso = (now + timedelta(minutes=5)).isoformat()
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        otp_hash = hashlib.sha256(otp_code.encode("utf-8")).hexdigest()

        with self.db.transaction() as conn:
            if self.db.fetchone(conn, "SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (uname,)):
                raise ValueError("Username already exists.")
            if self.db.fetchone(conn, "SELECT id FROM users WHERE LOWER(email) = ?", (em,)):
                raise ValueError("Email address is already registered.")
            prev = self.db.fetchone(
                conn,
                "SELECT id, last_sent_at FROM email_otp_verifications WHERE LOWER(email) = ? AND used_at IS NULL ORDER BY id DESC LIMIT 1",
                (em,),
            )
            if prev and prev.get("last_sent_at"):
                last_dt = datetime.fromisoformat(prev["last_sent_at"].replace("Z", "+00:00"))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                elapsed = (now - last_dt).total_seconds()
                if elapsed < 60:
                    wait_s = int(60 - elapsed) + 1
                    raise ValueError(f"Please wait {wait_s}s before requesting a new verification code.")
            # Invalidate any previous unused OTPs for this email
            self.db.execute(
                conn,
                "UPDATE email_otp_verifications SET used_at = ? WHERE LOWER(email) = ? AND used_at IS NULL",
                (now_iso, em),
            )
            self.db.execute(
                conn,
                "INSERT INTO email_otp_verifications (email, username, display_name, password_hash, otp_hash, attempts, max_attempts, expires_at, last_sent_at) "
                "VALUES (?, ?, ?, ?, ?, 0, 5, ?, ?)",
                (em, uname, dname, pw_hash, otp_hash, expires_iso, now_iso),
            )

        try:
            self._send_verification_email(em, otp_code)
        except Exception:
            with self.db.transaction() as conn:
                self.db.execute(
                    conn,
                    "UPDATE email_otp_verifications SET used_at = ? WHERE LOWER(email) = ? AND used_at IS NULL",
                    (datetime.now(timezone.utc).isoformat(), em),
                )
            raise
        self.log_audit(None, "anonymous", uname, "registration_otp_sent", ip_address=ip_address)
        return {
            "sent": True,
            "email": em,
            "expires_in_seconds": 300,
            "resend_cooldown_seconds": 60,
            "message": f"A 6-digit verification code has been sent to {em}.",
        }

    def verify_registration_otp(self, email: str, otp: str, ip_address: str | None = None) -> dict[str, Any]:
        """Verify 6-digit OTP, activate new normal user account, and issue JWT."""
        em = email.strip().lower()
        code = re.sub(r"\s+", "", otp.strip())
        if not re.match(r"^\d{6}$", code):
            raise PermissionError("Incorrect verification code. Please try again.")
        code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT * FROM email_otp_verifications WHERE LOWER(email) = ? AND used_at IS NULL ORDER BY id DESC LIMIT 1",
                (em,),
            )
            if not row:
                raise ValueError("Verification code expired. Request a new code.")
            if int(row.get("attempts") or 0) >= int(row.get("max_attempts") or 5):
                self.db.execute(conn, "UPDATE email_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
                raise PermissionError("Too many incorrect attempts. Please request a new verification code.")
            exp_dt = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= now:
                self.db.execute(conn, "UPDATE email_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
                raise ValueError("Verification code expired. Request a new code.")
            if not hmac.compare_digest(code_hash, row["otp_hash"]):
                self.db.execute(
                    conn,
                    "UPDATE email_otp_verifications SET attempts = attempts + 1 WHERE id = ?",
                    (row["id"],),
                )
                raise PermissionError("Incorrect verification code. Please try again.")

            if self.db.fetchone(conn, "SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (row["username"],)):
                raise ValueError("Username already exists.")
            if self.db.fetchone(conn, "SELECT id FROM users WHERE LOWER(email) = ?", (em,)):
                raise ValueError("Email address is already registered.")

            self.db.execute(conn, "UPDATE email_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
            uid = self.db.insert_returning_id(
                conn,
                "INSERT INTO users (username, display_name, email, role, password_hash, is_active, is_email_verified, email_verified_at, subscription_status) "
                "VALUES (?, ?, ?, 'user', ?, 1, 1, ?, 'inactive')",
                (row["username"], row["display_name"], em, row["password_hash"], now_iso),
            )
            self.db.execute(conn, "INSERT OR IGNORE INTO export_preferences (user_id) VALUES (?)", (uid,))
            dname = row["display_name"]

        token = self._issue_token({"sub": str(uid), "role": "user", "display_name": dname})
        self.log_audit(uid, "user", dname, "user_registered_email_verified", ip_address=ip_address)
        return {
            "access_token": token,
            "token_type": "bearer",
            "role": "user",
            "display_name": dname,
            "user_id": uid,
            "ai_access": False,
            "message": "Email verified successfully. Your Orbit account is ready.",
        }

    def send_login_otp(self, email: str, ip_address: str | None = None) -> dict[str, Any]:
        """Send a 6-digit login verification code to an existing active user's email."""
        em = email.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", em):
            raise ValueError("Please enter a valid email address.")
        self._check_email_rate_limit(em, "login_otp")

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        expires_iso = (now + timedelta(minutes=5)).isoformat()
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        otp_hash = hashlib.sha256(otp_code.encode("utf-8")).hexdigest()
        should_send = False
        user_id: int | None = None

        with self.db.transaction() as conn:
            prev = self.db.fetchone(
                conn,
                "SELECT id, last_sent_at FROM login_otp_verifications WHERE LOWER(email) = ? AND used_at IS NULL ORDER BY id DESC LIMIT 1",
                (em,),
            )
            if prev and prev.get("last_sent_at"):
                last_dt = datetime.fromisoformat(prev["last_sent_at"].replace("Z", "+00:00"))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                elapsed = (now - last_dt).total_seconds()
                if elapsed < 60:
                    wait_s = int(60 - elapsed) + 1
                    raise ValueError(f"Please wait {wait_s}s before requesting a new verification code.")

            user = self.db.fetchone(
                conn,
                "SELECT id, username, is_active, is_email_verified FROM users WHERE LOWER(COALESCE(email,'')) = ?",
                (em,),
            )
            if user and user.get("is_active") and int(user.get("is_email_verified") or 0):
                user_id = int(user["id"])
                should_send = True
                self.db.execute(
                    conn,
                    "UPDATE login_otp_verifications SET used_at = ? WHERE LOWER(email) = ? AND used_at IS NULL",
                    (now_iso, em),
                )
                self.db.execute(
                    conn,
                    "INSERT INTO login_otp_verifications (email, user_id, otp_hash, attempts, max_attempts, expires_at, last_sent_at) "
                    "VALUES (?, ?, ?, 0, 5, ?, ?)",
                    (em, user_id, otp_hash, expires_iso, now_iso),
                )

        if should_send:
            try:
                if "_send_verification_email" in self.__dict__:
                    self._send_verification_email(em, otp_code)
                else:
                    self._send_login_otp_email(em, otp_code)
            except Exception:
                with self.db.transaction() as conn:
                    self.db.execute(
                        conn,
                        "UPDATE login_otp_verifications SET used_at = ? WHERE LOWER(email) = ? AND used_at IS NULL",
                        (datetime.now(timezone.utc).isoformat(), em),
                    )
                raise
            self.log_audit(user_id, "anonymous", em, "login_otp_sent", ip_address=ip_address)

        return {
            "sent": True,
            "email": em,
            "expires_in_seconds": 300,
            "resend_cooldown_seconds": 60,
            "message": "If an account exists for that email, a 6-digit verification code has been sent.",
        }

    def verify_login_otp(self, email: str, otp: str, ip_address: str | None = None) -> dict[str, Any]:
        """Verify 6-digit login OTP and authenticate the user with their DB role and subscription."""
        em = email.strip().lower()
        code = re.sub(r"\s+", "", otp.strip())
        if not re.match(r"^\d{6}$", code):
            raise PermissionError("Incorrect verification code. Please try again.")
        code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT * FROM login_otp_verifications WHERE LOWER(email) = ? AND used_at IS NULL ORDER BY id DESC LIMIT 1",
                (em,),
            )
            if not row:
                raise ValueError("Verification code expired or invalid. Request a new code.")
            if int(row.get("attempts") or 0) >= int(row.get("max_attempts") or 5):
                self.db.execute(conn, "UPDATE login_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
                raise PermissionError("Too many incorrect attempts. Please request a new verification code.")
            exp_dt = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= now:
                self.db.execute(conn, "UPDATE login_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
                raise ValueError("Verification code expired. Request a new code.")
            if not hmac.compare_digest(code_hash, row["otp_hash"]):
                self.db.execute(
                    conn,
                    "UPDATE login_otp_verifications SET attempts = attempts + 1 WHERE id = ?",
                    (row["id"],),
                )
                raise PermissionError("Incorrect verification code. Please try again.")

            user = self.db.fetchone(
                conn,
                "SELECT id, username, display_name, email, role, is_active, is_email_verified, subscription_status, subscription_expires_at "
                "FROM users WHERE id = ?",
                (row["user_id"],),
            )
            if not user or not user.get("is_active"):
                raise PermissionError("Account is disabled or unavailable.")
            if not int(user.get("is_email_verified") or 0):
                raise PermissionError("Email address is not verified. Please verify your email before logging in.")

            self.db.execute(conn, "UPDATE login_otp_verifications SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
            uid = int(user["id"])
            role = user.get("role") or "user"
            display_name = user["display_name"] or user["username"]
            sub_status = user.get("subscription_status") or "inactive"
            ai_access = self._compute_ai_access(role, sub_status, user.get("subscription_expires_at"))

        token = self._issue_token({"sub": str(uid), "role": role, "display_name": display_name})
        self.log_audit(uid, role, display_name, "login_otp_success", ip_address=ip_address)
        return {
            "access_token": token,
            "token_type": "bearer",
            "role": role,
            "display_name": display_name,
            "user_id": uid,
            "ai_access": ai_access,
            "subscription_status": "active" if role == "admin" else sub_status,
        }

    def _check_email_rate_limit(
        self,
        email: str,
        action: str,
        max_requests: int = 5,
        window_seconds: int = 300,
        max_hourly: int = 6,
    ) -> None:
        if not self.rate_limiter.check(f"email:{action}:{email}", max_requests=max_requests, window_seconds=window_seconds):
            raise RateLimitError("Too many requests for this email address. Please try again later.")
        if not self.rate_limiter.check(f"email_hourly:{action}:{email}", max_requests=max_hourly, window_seconds=3600):
            raise RateLimitError("Maximum resend limit reached for this email address. Please try again later.")

    def _send_email(
        self,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
        context_label: str = "Email",
    ) -> None:
        nextjs_email_url = os.getenv("NEXTJS_EMAIL_API_URL", "").strip()
        if nextjs_email_url:
            internal_secret = os.getenv("ORBIT_INTERNAL_EMAIL_SECRET", "").strip()
            try:
                import httpx
                resp = httpx.post(
                    nextjs_email_url,
                    headers={
                        "Content-Type": "application/json",
                        **({"x-orbit-email-secret": internal_secret} if internal_secret else {}),
                    },
                    json={
                        "type": "custom",
                        "to": to_email,
                        "subject": subject,
                        "text": text_body,
                        "html": html_body,
                    },
                    timeout=12.0,
                )
                if resp.status_code >= 300:
                    logger.error("[ORBIT:EMAIL] Next.js Nodemailer API failed for %s status=%s", context_label, resp.status_code)
                    raise RuntimeError("Email delivery failed via Nodemailer service.")
                return
            except RuntimeError:
                raise
            except Exception as exc:
                logger.error("[ORBIT:EMAIL] Next.js Nodemailer API error for %s: %s", context_label, exc)
                raise RuntimeError("Email delivery failed. Please try again later.") from exc

        resend_key = os.getenv("RESEND_API_KEY", "").strip()
        if resend_key:
            raw_from = os.getenv("RESEND_FROM", "").strip() or "onboarding@resend.dev"
            resend_from = raw_from if "<" in raw_from else formataddr(("ORBIT", raw_from))
            try:
                import httpx
                resp = httpx.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                    json={
                        "from": resend_from,
                        "to": [to_email],
                        "subject": subject,
                        "text": text_body,
                        "html": html_body,
                    },
                    timeout=10.0,
                )
                if resp.status_code >= 300:
                    logger.error("[ORBIT:EMAIL] Resend API failed for %s status=%s", context_label, resp.status_code)
                    raise RuntimeError("Email delivery failed via email provider.")
                return
            except RuntimeError:
                raise
            except Exception as exc:
                logger.error("[ORBIT:EMAIL] Resend API error for %s: %s", context_label, exc)
                raise RuntimeError("Email delivery failed. Please try again later.") from exc

        host = os.getenv("SMTP_HOST", "").strip()
        if host:
            port = int(os.getenv("SMTP_PORT", "587"))
            smtp_user = os.getenv("SMTP_USER", "").strip()
            smtp_pass = os.getenv("SMTP_PASS", "").strip()
            if "gmail.com" in host.lower() and (not smtp_user or not smtp_pass):
                logger.error("[ORBIT:EMAIL] Gmail SMTP_HOST is set but SMTP_USER or SMTP_PASS is missing.")
                raise RuntimeError(
                    "Gmail SMTP requires SMTP_USER and SMTP_PASS (16-character Gmail App Password) in .env."
                )
            sender = os.getenv("SMTP_FROM", "").strip() or smtp_user or "noreply@orbit.local"
            from_name = os.getenv("SMTP_FROM_NAME", "ORBIT Admin").strip() or "ORBIT Admin"
            domain = sender.split("@")[-1].rstrip(">") if "@" in sender else "orbit.local"
            request_id = secrets.token_hex(8)
            ts = datetime.now(timezone.utc).isoformat()
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = sender if "<" in sender else formataddr((from_name, sender))
            msg["To"] = to_email
            msg["Reply-To"] = sender
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid(domain=domain)
            msg["X-Entity-Ref-ID"] = request_id
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            try:
                if port == 465:
                    with smtplib.SMTP_SSL(host, port, timeout=12) as s:
                        if smtp_user and smtp_pass:
                            s.login(smtp_user, smtp_pass)
                        s.send_message(msg)
                else:
                    with smtplib.SMTP(host, port, timeout=12) as s:
                        s.ehlo()
                        s.starttls()
                        s.ehlo()
                        if smtp_user and smtp_pass:
                            s.login(smtp_user, smtp_pass)
                        s.send_message(msg)
                logger.info(
                    "[ORBIT:EMAIL:METRICS] request_id=%s context=%s status=accepted_by_smtp host=%s timestamp=%s",
                    request_id,
                    context_label,
                    host,
                    ts,
                )
                return
            except smtplib.SMTPAuthenticationError as exc:
                logger.error(
                    "[ORBIT:EMAIL:METRICS] request_id=%s context=%s status=failed reason=auth_error timestamp=%s",
                    request_id,
                    context_label,
                    ts,
                )
                raise RuntimeError(
                    "SMTP authentication failed. For Gmail, use your Gmail address in SMTP_USER and a 16-character Gmail App Password in SMTP_PASS."
                ) from exc
            except Exception as exc:
                logger.error(
                    "[ORBIT:EMAIL:METRICS] request_id=%s context=%s status=failed host=%s port=%s timestamp=%s error=%s",
                    request_id,
                    context_label,
                    host,
                    port,
                    ts,
                    exc,
                )
                raise RuntimeError("Failed to deliver email via SMTP. Check SMTP host, port, and credentials.") from exc

        if self.settings.environment == "test":
            return
        logger.error("[ORBIT:EMAIL] No SMTP_HOST or RESEND_API_KEY configured.")
        raise RuntimeError(
            "Email service is not configured. Set SMTP_HOST, SMTP_USER, SMTP_PASS (Gmail App Password) or RESEND_API_KEY."
        )

    async def _post_otp_to_mail_url(self, to_email: str, otp_code: str) -> None:
        mail_url = os.getenv("MAIL_URL", "").strip()
        mail_secret = os.getenv("MAIL_SECRET", "").strip()
        if not mail_secret:
            logger.error("[ORBIT:EMAIL] MAIL_URL is set but MAIL_SECRET is missing.")
            raise RuntimeError("Email delivery is not configured properly.")
        import httpx
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    mail_url,
                    headers={"x-mail-secret": mail_secret, "Content-Type": "application/json"},
                    json={"to": to_email, "otp": otp_code},
                )
            if resp.status_code >= 300:
                logger.error("[ORBIT:EMAIL] MAIL_URL returned status=%s", resp.status_code)
                raise RuntimeError("Failed to deliver verification email. Please try again later.")
        except RuntimeError:
            raise
        except Exception as exc:
            logger.error("[ORBIT:EMAIL] MAIL_URL request failed: %s", exc)
            raise RuntimeError("Failed to deliver verification email. Please try again later.") from exc

    def _send_verification_email(self, to_email: str, otp_code: str) -> None:
        if os.getenv("MAIL_URL", "").strip():
            asyncio.run(self._post_otp_to_mail_url(to_email, otp_code))
            return
        subject = f"{otp_code} is your ORBIT verification code"
        body = (
            "Hi,\n\n"
            f"Your ORBIT verification code is: {otp_code}\n"
            "It expires in 5 minutes and can be used only once.\n\n"
            "If you did not ask for this code, you can ignore this email.\n\n"
            "ORBIT\n"
        )
        html_body = (
            "<div style=\"font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827;\">"
            "<p>Hi,</p>"
            f"<p>Your ORBIT verification code is: {otp_code}<br/>"
            "It expires in 5 minutes and can be used only once.</p>"
            "<p>If you did not ask for this code, you can ignore this email.</p>"
            "<p style=\"color:#6b7280;\">ORBIT</p>"
            "</div>"
        )
        self._send_email(to_email, subject, body, html_body, context_label="Verification email")

    def _send_login_otp_email(self, to_email: str, otp_code: str) -> None:
        if os.getenv("MAIL_URL", "").strip():
            asyncio.run(self._post_otp_to_mail_url(to_email, otp_code))
            return
        subject = f"{otp_code} is your ORBIT login code"
        body = (
            "Hi,\n\n"
            f"Your ORBIT login code is: {otp_code}\n"
            "It expires in 5 minutes and can be used only once.\n\n"
            "If you did not ask for this code, you can ignore this email.\n\n"
            "ORBIT\n"
        )
        html_body = (
            "<div style=\"font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827;\">"
            "<p>Hi,</p>"
            f"<p>Your ORBIT login code is: {otp_code}<br/>"
            "It expires in 5 minutes and can be used only once.</p>"
            "<p>If you did not ask for this code, you can ignore this email.</p>"
            "<p style=\"color:#6b7280;\">ORBIT</p>"
            "</div>"
        )
        self._send_email(to_email, subject, body, html_body, context_label="Login OTP email")

    def _resolve_reset_base_url(self) -> str:
        configured = (self.settings.frontend_reset_url or os.getenv("FRONTEND_RESET_URL", "")).strip()
        if configured:
            return configured
        if self.settings.environment == "development":
            return "http://localhost:3000/login"
        raise RuntimeError("FRONTEND_RESET_URL must be configured outside development.")

    def request_password_reset(self, email: str, reset_base_url: str | None = None) -> dict[str, Any]:
        em = email.strip().lower()
        self._check_email_rate_limit(em, "password_reset")
        dev_token: str | None = None
        audit_user: tuple[int, str, str] | None = None
        raw_token: str | None = None
        with self.db.transaction() as conn:
            user = self.db.fetchone(conn, "SELECT id, username, email, is_active FROM users WHERE LOWER(email) = ?", (em,))
            if user and user.get("is_active"):
                raw_token = secrets.token_urlsafe(32)
                tok_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
                expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
                self.db.execute(
                    conn,
                    "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
                    (user["id"], tok_hash, expires),
                )
                audit_user = (int(user["id"]), user["username"], user["email"])
                if self.settings.environment != "production":
                    dev_token = raw_token
        if audit_user and raw_token:
            try:
                base = (reset_base_url or self._resolve_reset_base_url()).strip()
                sep = "&" if "?" in base else "?"
                self._send_reset_email(audit_user[2], audit_user[1], f"{base}{sep}reset_token={raw_token}")
            except Exception as exc:
                logger.error("[ORBIT:EMAIL] Password reset email failed for user_id=%s: %s", audit_user[0], exc)
            self.log_audit(audit_user[0], "user", audit_user[1], "password_reset_requested")
        out: dict[str, Any] = {
            "message": "If an account matches that email, a password reset link has been sent."
        }
        if dev_token and not os.getenv("SMTP_HOST") and not os.getenv("RESEND_API_KEY"):
            out["dev_reset_token"] = dev_token
        return out

    def _send_reset_email(self, to_email: str, username: str, reset_link: str) -> None:
        subject = "ORBIT Password Reset"
        text_body = (
            f"Hi {username},\n\n"
            "Reset your ORBIT password using this link (valid for 30 minutes):\n"
            f"{reset_link}\n\n"
            "If you did not request a password reset, you can safely ignore this email.\n"
        )
        safe_name = html.escape(username)
        safe_link = html.escape(reset_link, quote=True)
        html_body = (
            "<div style=\"font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;"
            "color:#0f172a;background:#f8fafc;border-radius:12px;\">"
            "<h2 style=\"margin:0 0 12px;font-size:18px;color:#0f172a;\">ORBIT Password Reset</h2>"
            f"<p style=\"margin:0 0 12px;font-size:14px;line-height:1.5;color:#334155;\">Hi {safe_name},</p>"
            "<p style=\"margin:0 0 16px;font-size:14px;line-height:1.5;color:#334155;\">"
            "Click the button below to reset your ORBIT password. This link expires in 30 minutes.</p>"
            f"<div style=\"text-align:center;margin:0 0 16px;\">"
            f"<a href=\"{safe_link}\" style=\"display:inline-block;padding:12px 24px;background:#0f172a;"
            "color:#38bdf8;text-decoration:none;font-weight:700;border-radius:8px;font-size:14px;\">Reset Password</a>"
            "</div>"
            f"<p style=\"margin:0 0 12px;font-size:12px;color:#64748b;word-break:break-all;\">"
            f"Or copy this link into your browser: {safe_link}</p>"
            "<p style=\"margin:0;font-size:12px;color:#64748b;\">"
            "If you did not request a password reset, you can safely ignore this email.</p>"
            "</div>"
        )
        self._send_email(to_email, subject, text_body, html_body, context_label="Password reset email")

    def reset_password_with_token(self, token: str, new_password: str, confirm_password: str) -> dict[str, Any]:
        if new_password != confirm_password:
            raise ValueError("Passwords do not match.")
        if len(new_password) < 8 or not re.search(r"[A-Za-z]", new_password) or not re.search(r"\d", new_password):
            raise ValueError("Password must be at least 8 characters and include both letters and numbers.")
        tok_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT id, user_id, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
                (tok_hash,),
            )
            if not row or row.get("used_at"):
                raise ValueError("Invalid or already used reset token.")
            exp_dt = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= datetime.now(timezone.utc):
                raise ValueError("Reset token has expired.")
            self.db.execute(
                conn,
                "UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
                (hash_password(new_password), row["user_id"]),
            )
            self.db.execute(conn, "UPDATE password_reset_tokens SET used_at = ? WHERE id = ?", (now_iso, row["id"]))
        self.log_audit(row["user_id"], "user", str(row["user_id"]), "password_reset_completed")
        return {"reset": True, "message": "Password updated successfully. You can now log in."}

    def get_subscription_info(self, user_id: int, role: str) -> dict[str, Any]:
        price = float(os.getenv("ORBIT_MONTHLY_PRICE_USD", "4.99"))
        payment_configured = bool(os.getenv("STRIPE_SECRET_KEY", "").strip())
        if role == "admin":
            return {
                "plan": "admin_unlimited",
                "status": "active",
                "ai_access": True,
                "monthly_price_usd": price,
                "start_date": None,
                "expires_at": None,
                "payment_status": "admin_free",
                "payment_reference": None,
                "payment_configured": payment_configured,
                "is_admin": True,
            }
        with self.db.transaction() as conn:
            u = self.db.fetchone(
                conn,
                "SELECT subscription_status, subscription_plan, subscription_start_at, subscription_expires_at, "
                "subscription_cancelled_at, payment_status, payment_reference FROM users WHERE id = ?",
                (user_id,),
            )
            if not u:
                raise ValueError("User not found.")
            ai_ok = self._compute_ai_access(role, u.get("subscription_status"), u.get("subscription_expires_at"))
            status = u.get("subscription_status") or "inactive"
            if status in ("active", "cancelled") and not ai_ok:
                status = "expired"
                self.db.execute(conn, "UPDATE users SET subscription_status = 'expired' WHERE id = ?", (user_id,))
            return {
                "plan": u.get("subscription_plan") or "orbit_ai_monthly",
                "status": status,
                "ai_access": ai_ok,
                "monthly_price_usd": price,
                "start_date": u.get("subscription_start_at"),
                "expires_at": u.get("subscription_expires_at"),
                "cancelled_at": u.get("subscription_cancelled_at"),
                "payment_status": u.get("payment_status") or "unpaid",
                "payment_reference": u.get("payment_reference"),
                "payment_configured": payment_configured,
                "is_admin": False,
            }

    def activate_paid_subscription(
        self,
        user_id: int,
        payment_reference: str,
        payment_status: str = "paid",
        plan: str = "orbit_ai_monthly",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        expires = (now + timedelta(days=30)).isoformat()
        with self.db.transaction() as conn:
            user = self.db.fetchone(conn, "SELECT id, role FROM users WHERE id = ?", (user_id,))
            if not user:
                raise ValueError("User not found.")
            role = user.get("role") or "user"
            self.db.execute(
                conn,
                "UPDATE users SET subscription_status = 'active', subscription_plan = ?, "
                "subscription_start_at = ?, subscription_expires_at = ?, subscription_cancelled_at = NULL, "
                "payment_status = ?, payment_reference = ?, updated_at = datetime('now') WHERE id = ?",
                (plan, now_iso, expires, payment_status, payment_reference, user_id),
            )
        self.log_audit(user_id, role, str(user_id), "subscription_activated", details={"payment_reference": payment_reference})
        return self.get_subscription_info(user_id, role)

    def create_stripe_checkout(self, user_id: int, role: str, success_url: str, cancel_url: str) -> dict[str, Any]:
        if role == "admin":
            return {"already_active": True, "subscription": self.get_subscription_info(user_id, role)}
        stripe_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
        if not stripe_key:
            raise RuntimeError(
                "Payment provider is not configured. Set STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET in .env."
            )
        price_cents = int(round(float(os.getenv("ORBIT_MONTHLY_PRICE_USD", "4.99")) * 100))
        import httpx
        form = {
            "mode": "subscription",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": str(user_id),
            "metadata[user_id]": str(user_id),
            "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][unit_amount]": str(price_cents),
            "line_items[0][price_data][recurring][interval]": "month",
            "line_items[0][price_data][product_data][name]": "Cine2 ORBIT AI Monthly",
            "line_items[0][quantity]": "1",
        }
        resp = httpx.post(
            "https://api.stripe.com/v1/checkout/sessions",
            headers={"Authorization": f"Bearer {stripe_key}"},
            data=form,
            timeout=15.0,
        )
        if resp.status_code >= 300:
            logger.error("[ORBIT:PAY] Stripe checkout creation failed status=%s", resp.status_code)
            raise RuntimeError("Could not initialize payment checkout session.")
        data = resp.json()
        return {"checkout_url": data.get("url"), "session_id": data.get("id")}

    def verify_stripe_checkout(self, user_id: int, role: str, session_id: str) -> dict[str, Any]:
        if role == "admin":
            return self.get_subscription_info(user_id, role)
        stripe_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
        if not stripe_key:
            raise RuntimeError("Payment provider is not configured (STRIPE_SECRET_KEY missing).")
        import httpx
        resp = httpx.get(
            f"https://api.stripe.com/v1/checkout/sessions/{session_id}",
            headers={"Authorization": f"Bearer {stripe_key}"},
            timeout=15.0,
        )
        if resp.status_code >= 300:
            raise ValueError("Invalid or unknown payment session.")
        sess = resp.json()
        ref_uid = str(sess.get("client_reference_id") or (sess.get("metadata") or {}).get("user_id") or "")
        if ref_uid != str(user_id):
            raise PermissionError("Payment session does not belong to the authenticated user.")
        if sess.get("payment_status") != "paid":
            raise PermissionError("Payment has not been completed.")
        return self.activate_paid_subscription(user_id, payment_reference=session_id, payment_status="paid")

    def handle_stripe_webhook(self, payload_bytes: bytes, sig_header: str) -> dict[str, Any]:
        wh_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
        if not wh_secret:
            raise RuntimeError("Stripe webhook secret is not configured (STRIPE_WEBHOOK_SECRET).")
        parts = {}
        for item in (sig_header or "").split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts.setdefault(k.strip(), []).append(v.strip())
        ts_list = parts.get("t", [])
        v1_list = parts.get("v1", [])
        if not ts_list or not v1_list:
            raise PermissionError("Missing Stripe signature header.")
        ts = ts_list[0]
        if abs(int(datetime.now(timezone.utc).timestamp()) - int(ts)) > 300:
            raise PermissionError("Stripe webhook timestamp outside tolerance.")
        signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
        expected = hmac.new(wh_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(expected, sig) for sig in v1_list):
            raise PermissionError("Invalid Stripe webhook signature.")

        event = json.loads(payload_bytes.decode("utf-8"))
        ev_type = event.get("type", "")
        obj = (event.get("data") or {}).get("object") or {}
        if ev_type == "checkout.session.completed" and obj.get("payment_status") == "paid":
            uid_str = str(obj.get("client_reference_id") or (obj.get("metadata") or {}).get("user_id") or "")
            if uid_str.isdigit():
                self.activate_paid_subscription(
                    int(uid_str),
                    payment_reference=str(obj.get("id") or "stripe_webhook"),
                    payment_status="paid",
                )
        return {"received": True, "type": ev_type}

    def subscribe_monthly(self, user_id: int, role: str) -> dict[str, Any]:
        if role == "admin":
            return self.get_subscription_info(user_id, role)
        if self.settings.environment != "test":
            raise RuntimeError(
                "Payment verification required. Use Stripe Checkout (/api/subscription/checkout) with STRIPE_SECRET_KEY."
            )
        return self.activate_paid_subscription(user_id, payment_reference="test_sub", payment_status="test_paid")

    def cancel_subscription(self, user_id: int, role: str) -> dict[str, Any]:
        if role == "admin":
            return self.get_subscription_info(user_id, role)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                "UPDATE users SET subscription_status = 'cancelled', subscription_cancelled_at = ?, updated_at = datetime('now') WHERE id = ?",
                (now_iso, user_id),
            )
        self.log_audit(user_id, role, str(user_id), "subscription_cancelled")
        return self.get_subscription_info(user_id, role)

    def list_users_admin(self, search: str | None = None, role_filter: str | None = None) -> list[dict[str, Any]]:
        where = ["1=1"]
        params: list[Any] = []
        if search:
            where.append("(LOWER(username) LIKE ? OR LOWER(COALESCE(email,'')) LIKE ? OR LOWER(display_name) LIKE ?)")
            q = f"%{search.strip().lower()}%"
            params.extend([q, q, q])
        if role_filter and role_filter != "all":
            where.append("role = ?")
            params.append(role_filter)
        with self.db.transaction() as conn:
            rows = self.db.fetchall(
                conn,
                f"SELECT id, username, display_name, email, role, is_active, subscription_status, subscription_expires_at, created_at "
                f"FROM users WHERE {' AND '.join(where)} ORDER BY id ASC",
                tuple(params),
            )
            for r in rows:
                r["ai_access"] = self._compute_ai_access(r.get("role") or "user", r.get("subscription_status"), r.get("subscription_expires_at"))
            return rows

    def update_user_admin(self, admin_id: int, target_id: int, role: str | None = None, is_active: bool | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            target = self.db.fetchone(conn, "SELECT id, username, role, is_active FROM users WHERE id = ?", (target_id,))
            if not target:
                raise ValueError("User not found.")
            if target_id == admin_id and (role == "user" or is_active is False):
                raise PermissionError("Administrator cannot demote or deactivate themselves.")
            if role in ("admin", "user"):
                self.db.execute(conn, "UPDATE users SET role = ?, updated_at = datetime('now') WHERE id = ?", (role, target_id))
            if is_active is not None:
                self.db.execute(conn, "UPDATE users SET is_active = ?, updated_at = datetime('now') WHERE id = ?", (1 if is_active else 0, target_id))
        self.log_audit(admin_id, "admin", str(admin_id), "admin_user_updated", resource_type="user", resource_id=str(target_id))
        return next(u for u in self.list_users_admin() if u["id"] == target_id)

    def delete_user_admin(self, admin_id: int, target_id: int) -> dict[str, Any]:
        if admin_id == target_id:
            raise PermissionError("Administrator cannot delete their own account.")
        with self.db.transaction() as conn:
            target = self.db.fetchone(conn, "SELECT id, username, role FROM users WHERE id = ?", (target_id,))
            if not target:
                raise ValueError("User not found.")
            if target.get("role") == "admin":
                raise PermissionError("Cannot permanently delete an administrator account.")
            self.db.execute(conn, "DELETE FROM users WHERE id = ?", (target_id,))
        self.log_audit(admin_id, "admin", str(admin_id), "admin_user_deleted", resource_type="user", resource_id=str(target_id))
        return {"deleted": True, "user_id": target_id, "username": target["username"]}

    def login_guest(self, guest_name: str, ip_address: str | None = None) -> dict[str, Any]:
        clean_name = " ".join(guest_name.strip().split())[:60]
        if not clean_name:
            raise ValueError("Guest name is required.")
        raw_jti = secrets.token_urlsafe(24)
        token_hash = hashlib.sha256(raw_jti.encode("utf-8")).hexdigest()
        expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                "INSERT INTO guest_sessions (guest_name, token_hash, expires_at) VALUES (?, ?, ?)",
                (clean_name, token_hash, expires),
            )
        # Role is strictly 'guest' regardless of guest_name (e.g., even if guest_name == 'admin' or 'Boss').
        token = self._issue_token({"sub": f"guest:{token_hash[:12]}", "role": "guest", "display_name": clean_name, "jti": raw_jti}, hours=12)
        self.log_audit(None, "guest", clean_name, "guest_login", ip_address=ip_address)
        return {"access_token": token, "token_type": "bearer", "role": "guest", "display_name": clean_name}

    def _issue_token(self, claims: dict[str, Any], hours: int = 168) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            **claims,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=hours)).timestamp()),
        }
        body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
        return f"{body}.{_b64url_encode(sig)}"

    def revoke_token(self, token: str) -> None:
        if token:
            self._revoked_token_hashes.add(hashlib.sha256(token.encode("utf-8")).hexdigest())
            logger.info("[ORBIT:AUTH] Session token revoked on logout.")

    def verify_token(self, token: str) -> dict[str, Any]:
        if not token or "." not in token:
            logger.warning("[ORBIT:AUTH] JWT rejected: category=missing_or_malformed")
            raise PermissionError("Invalid authentication token.")
        tok_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        if tok_hash in self._revoked_token_hashes:
            logger.warning("[ORBIT:AUTH] JWT rejected: category=revoked_logout")
            raise PermissionError("Session has been logged out.")
        try:
            body, sig_b64 = token.split(".", 1)
            expected_sig = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
            actual_sig = _b64url_decode(sig_b64)
        except Exception:
            logger.warning("[ORBIT:AUTH] JWT rejected: category=malformed_encoding")
            raise PermissionError("Invalid authentication token.")
        if not hmac.compare_digest(expected_sig, actual_sig):
            logger.warning("[ORBIT:AUTH] JWT rejected: category=invalid_signature")
            raise PermissionError("Invalid token signature.")
        try:
            payload = json.loads(_b64url_decode(body).decode("utf-8"))
        except Exception:
            logger.warning("[ORBIT:AUTH] JWT rejected: category=invalid_payload")
            raise PermissionError("Invalid authentication token.")
        if int(payload.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
            logger.warning("[ORBIT:AUTH] JWT rejected: category=expired sub=%s", payload.get("sub"))
            raise PermissionError("Authentication token expired.")
        role = payload.get("role")
        if role not in ("admin", "user", "guest"):
            logger.warning("[ORBIT:AUTH] JWT rejected: category=invalid_role")
            raise PermissionError("Invalid token role.")
        if role in ("admin", "user"):
            sub_str = str(payload.get("sub", ""))
            if not sub_str.isdigit():
                logger.warning("[ORBIT:AUTH] JWT rejected: category=invalid_sub_type")
                raise PermissionError("Invalid user identifier in token.")
            with self.db.transaction() as conn:
                row = self.db.fetchone(conn, "SELECT is_active, role, is_email_verified FROM users WHERE id = ?", (int(sub_str),))
                if not row or not row.get("is_active"):
                    logger.warning("[ORBIT:AUTH] JWT rejected: category=user_missing_or_disabled sub=%s", sub_str)
                    raise PermissionError("Account is disabled or deleted.")
                if not int(row.get("is_email_verified") or 0):
                    logger.warning("[ORBIT:AUTH] JWT rejected: category=email_unverified sub=%s", sub_str)
                    raise PermissionError("Email address is not verified.")
                payload["role"] = row.get("role") or role
        return payload

    def log_audit(
        self,
        user_id: int | None,
        actor_role: str,
        actor_name: str,
        event_type: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> None:
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                """
                INSERT INTO audit_logs (user_id, actor_role, actor_name, event_type, resource_type, resource_id, details_json, ip_address)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    actor_role,
                    actor_name,
                    event_type,
                    resource_type,
                    resource_id,
                    json.dumps(details or {}),
                    ip_address,
                ),
            )

    def list_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            return self.db.fetchall(
                conn, "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
            )
