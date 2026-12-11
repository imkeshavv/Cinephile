"""Authentication, authorization (Admin & Guest), and security audit service for ORBIT."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any

logger = logging.getLogger("orbit.auth")

from app.config import Settings
from app.db.database import DatabaseManager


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

    def __init__(self, db: DatabaseManager, settings: Settings):
        self.db = db
        self.settings = settings
        # Ephemeral secret fallback if ORBIT_JWT_SECRET is not set in .env
        self._secret = (
            settings.jwt_secret
            or os.getenv("ORBIT_JWT_SECRET", "")
            or self._load_or_create_local_secret()
        ).encode("utf-8")
        self._revoked_token_hashes: set[str] = set()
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
        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT id, password_hash FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1",
            )
            return bool(row and row.get("password_hash"))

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
                cur = self.db.execute(
                    conn,
                    "INSERT INTO users (username, display_name, role, password_hash) VALUES (?, ?, 'admin', ?)",
                    (username.strip(), display_name.strip() or "Boss", pw_hash),
                )
                uid = int(cur.lastrowid)
        token = self._issue_token({"sub": str(uid), "role": "admin", "display_name": display_name.strip() or "Boss"})
        self.log_audit(uid, "admin", display_name.strip() or "Boss", "admin_setup")
        return {"access_token": token, "token_type": "bearer", "role": "admin", "display_name": display_name.strip() or "Boss"}

    def login_admin(self, username: str, password: str, ip_address: str | None = None) -> dict[str, Any]:
        """Log in either an administrator or a normal registered user with username/email + password only."""
        ident = username.strip()
        with self.db.transaction() as conn:
            user = self.db.fetchone(
                conn,
                "SELECT id, username, display_name, email, role, password_hash, is_active, subscription_status, subscription_expires_at "
                "FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(COALESCE(email,'')) = LOWER(?)",
                (ident, ident),
            )
            if not user or not user.get("is_active"):
                self.log_audit(None, "anonymous", username, "login_failed", ip_address=ip_address)
                raise PermissionError("Invalid credentials.")
            if not verify_password(password, user.get("password_hash")):
                self.log_audit(user["id"], "anonymous", username, "login_failed", ip_address=ip_address)
                raise PermissionError("Invalid credentials.")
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

        self._send_verification_email(em, otp_code)
        self.log_audit(None, "anonymous", uname, "registration_otp_sent", ip_address=ip_address)
        out: dict[str, Any] = {
            "sent": True,
            "email": em,
            "expires_in_seconds": 300,
            "resend_cooldown_seconds": 60,
            "message": f"A 6-digit verification code has been sent to {em}.",
        }
        if self.settings.environment != "production" and not os.getenv("SMTP_HOST") and not os.getenv("RESEND_API_KEY"):
            out["dev_otp"] = otp_code
        return out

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
            cur = self.db.execute(
                conn,
                "INSERT INTO users (username, display_name, email, role, password_hash, is_active, subscription_status) "
                "VALUES (?, ?, ?, 'user', ?, 1, 'inactive')",
                (row["username"], row["display_name"], em, row["password_hash"]),
            )
            uid = int(cur.lastrowid)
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

    @staticmethod
    def _send_verification_email(to_email: str, otp_code: str) -> None:
        subject = "Verify your Orbit account"
        body = (
            "Hello,\n\n"
            "Welcome to Orbit!\n\n"
            "Your email verification code is:\n\n"
            f"{otp_code}\n\n"
            "This code expires in 5 minutes.\n\n"
            "If you did not request this verification, you can ignore this email.\n\n"
            "Regards,\nOrbit Team\n"
        )
        resend_key = os.getenv("RESEND_API_KEY", "").strip()
        if resend_key:
            try:
                import httpx
                httpx.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                    json={
                        "from": os.getenv("RESEND_FROM", "Orbit <onboarding@resend.dev>"),
                        "to": [to_email],
                        "subject": subject,
                        "text": body,
                    },
                    timeout=10.0,
                )
                return
            except Exception:
                pass
        host = os.getenv("SMTP_HOST", "").strip()
        if not host:
            return
        port = int(os.getenv("SMTP_PORT", "587"))
        smtp_user = os.getenv("SMTP_USER", "").strip()
        smtp_pass = os.getenv("SMTP_PASS", "").strip()
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = os.getenv("SMTP_FROM", smtp_user or "noreply@orbit.local")
        msg["To"] = to_email
        msg.set_content(body)
        try:
            with smtplib.SMTP(host, port, timeout=10) as s:
                s.starttls()
                if smtp_user and smtp_pass:
                    s.login(smtp_user, smtp_pass)
                s.send_message(msg)
        except Exception:
            pass

    def request_password_reset(self, email: str, reset_base_url: str = "http://localhost:3000/login") -> dict[str, Any]:
        em = email.strip().lower()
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
            self._send_reset_email(audit_user[2], audit_user[1], f"{reset_base_url}?reset_token={raw_token}")
            self.log_audit(audit_user[0], "user", audit_user[1], "password_reset_requested")
        out: dict[str, Any] = {
            "message": "If an account matches that email, a password reset link has been sent."
        }
        if dev_token and not os.getenv("SMTP_HOST"):
            out["dev_reset_token"] = dev_token
        return out

    @staticmethod
    def _send_reset_email(to_email: str, username: str, reset_link: str) -> None:
        host = os.getenv("SMTP_HOST", "").strip()
        if not host:
            return
        port = int(os.getenv("SMTP_PORT", "587"))
        smtp_user = os.getenv("SMTP_USER", "").strip()
        smtp_pass = os.getenv("SMTP_PASS", "").strip()
        msg = EmailMessage()
        msg["Subject"] = "ORBIT Password Reset"
        msg["From"] = os.getenv("SMTP_FROM", smtp_user or "noreply@orbit.local")
        msg["To"] = to_email
        msg.set_content(f"Hi {username},\n\nReset your ORBIT password using this link (valid for 30 minutes):\n{reset_link}\n")
        try:
            with smtplib.SMTP(host, port, timeout=10) as s:
                s.starttls()
                if smtp_user and smtp_pass:
                    s.login(smtp_user, smtp_pass)
                s.send_message(msg)
        except Exception:
            pass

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
        if role == "admin":
            return {
                "plan": "admin_unlimited",
                "status": "active",
                "ai_access": True,
                "monthly_price_usd": price,
                "expires_at": None,
                "is_admin": True,
            }
        with self.db.transaction() as conn:
            u = self.db.fetchone(
                conn,
                "SELECT subscription_status, subscription_plan, subscription_expires_at, subscription_cancelled_at FROM users WHERE id = ?",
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
                "expires_at": u.get("subscription_expires_at"),
                "cancelled_at": u.get("subscription_cancelled_at"),
                "is_admin": False,
            }

    def subscribe_monthly(self, user_id: int, role: str) -> dict[str, Any]:
        if role == "admin":
            return self.get_subscription_info(user_id, role)
        expires = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                "UPDATE users SET subscription_status = 'active', subscription_plan = 'orbit_ai_monthly', "
                "subscription_expires_at = ?, subscription_cancelled_at = NULL, updated_at = datetime('now') WHERE id = ?",
                (expires, user_id),
            )
        self.log_audit(user_id, role, str(user_id), "subscription_activated")
        return self.get_subscription_info(user_id, role)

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
                row = self.db.fetchone(conn, "SELECT is_active, role FROM users WHERE id = ?", (int(sub_str),))
                if not row or not row.get("is_active"):
                    logger.warning("[ORBIT:AUTH] JWT rejected: category=user_missing_or_disabled sub=%s", sub_str)
                    raise PermissionError("Account is disabled or deleted.")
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
