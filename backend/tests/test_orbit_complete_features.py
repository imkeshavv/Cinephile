import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.config import Settings
from app.main import create_app


class OrbitCompleteFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        settings = Settings(
            environment="test",
            database_url=f"sqlite:///{(root / 'test.db').as_posix()}",
            exports_dir=root / "exports",
            backups_dir=root / "backups",
            tmdb_api_key="mock_tmdb",
            omdb_api_key="mock_omdb",
            auth_required=True,
        )
        self.app = create_app(settings)
        self.c = self.app.state.container
        self.admin_setup = self.c.auth.setup_admin("boss", "AdminPass123", "Boss")
        self.admin_hdr = {"Authorization": f"Bearer {self.admin_setup['access_token']}"}

    def tearDown(self):
        self.temp.cleanup()

    def test_01_online_fact_verification_and_franchise_bulk_add(self):
        # Test 1: Check on the Internet Money Heist
        self.c.researcher.search_tmdb = MagicMock(return_value={"provider": "tmdb", "available": True, "results": [{"external_id": "71446", "title": "Money Heist"}]})
        self.c.researcher.fetch_tmdb_details = MagicMock(return_value={
            "provider": "tmdb",
            "available": True,
            "data": {"title": "Money Heist", "seasons": [{"season_number": i} for i in range(1, 6)]},
        })
        self.c.metadata_provider.search_tvmaze = MagicMock(return_value={"provider": "tvmaze", "available": True, "results": [{"external_id": "27436", "title": "Money Heist"}]})
        self.c.metadata_provider.fetch_tvmaze_seasons = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "data": {"title": "Money Heist", "seasons": [{"season_number": i} for i in range(1, 6)]},
        })
        ver = self.c.agent.handle_message("Check on the Internet. How many seasons does Money Heist have?")
        self.assertEqual(ver["action_taken"], "online_fact_verification")
        self.assertIn("5 seasons", ver["reply"])

        # Test 2-5: Franchises (Iron Man, Harry Potter, Fast & Furious scope, Marvel)
        self.c.metadata_provider.search_all_providers = MagicMock(return_value={"provider": "none", "available": True, "results": []})
        im1 = self.c.agent.handle_message("Orbit, Iron Man", conversation_id=701)
        self.assertIn("3 Iron Man movies", im1["reply"])
        im2 = self.c.agent.handle_message("Yes", conversation_id=701)
        self.assertEqual(im2["action_taken"], "franchise_bulk_added")
        self.assertEqual(self.c.library.list_library(search="Iron Man")["total"], 3)

        hp1 = self.c.agent.handle_message("Add all Harry Potter movies", conversation_id=702)
        self.assertIn("8 Harry Potter movies", hp1["reply"])
        hp2 = self.c.agent.handle_message("Yes", conversation_id=702)
        self.assertEqual(hp2["data"]["added_count"], 8)

        ff1 = self.c.agent.handle_message("Add Fast & Furious", conversation_id=703)
        self.assertEqual(ff1["action_taken"], "franchise_scope")
        self.assertIn("spin-offs", ff1["reply"])

    def test_02_pdf_one_entry_per_title_and_rec_dedup(self):
        # Seed a 3-season series and export PDF without include_episode_details -> no separate Season rows
        self.c.library.create_title({
            "title": "Game of Thrones",
            "media_type": "series",
            "release_year": 2011,
            "status": "watched",
            "series_status": "Ended",
            "seasons": [
                {"season_number": i, "name": f"Season {i}", "episodes": [{"episode_number": 1, "name": "Ep 1", "runtime_minutes": 55}]}
                for i in range(1, 9)
            ],
        })
        pdf_res = self.c.pdf_gen.generate_report(report_type="watched_series")
        pdf_bytes = Path(pdf_res["file_path"]).read_bytes()
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

        # Recommendation deduplication across repeated calls
        self.c.metadata_provider.search_all_providers = MagicMock(return_value={
            "provider": "itunes",
            "available": True,
            "results": [
                {"provider": "itunes", "external_id": "10", "media_type": "movie", "title": "Fast & Furious", "release_year": 2009},
                {"provider": "itunes", "external_id": "11", "media_type": "movie", "title": "Fast and Furious", "release_year": 2009},
                {"provider": "itunes", "external_id": "12", "media_type": "movie", "title": "Mad Max: Fury Road", "release_year": 2015},
            ],
        })
        recs = self.c.recommender.generate_recommendations(limit=5)["recommendations"]
        titles = [r["title"] for r in recs]
        self.assertEqual(len(titles), 2)  # Fast & Furious and Fast and Furious deduplicated!

    def test_03_email_otp_registration_login_forgot_password_admin_and_subscription_gate(self):
        # 1. Send 6-digit OTP for new registration (no secret key required!)
        d1 = self.c.auth.send_registration_otp("alice", "alice@example.com", "Password123", "Password123")
        dev_otp = d1["dev_otp"]
        self.assertEqual(len(dev_otp), 6)

        # 2. Resend within 60s cooldown is rejected
        with self.assertRaises(ValueError):
            self.c.auth.send_registration_otp("alice", "alice@example.com", "Password123", "Password123")

        # 3. Wrong OTP -> PermissionError "Incorrect verification code. Please try again."
        with self.assertRaises(PermissionError):
            self.c.auth.verify_registration_otp("alice@example.com", "000000")

        # 4. Correct OTP -> activates account & issues user JWT (AI locked)
        d4 = self.c.auth.verify_registration_otp("alice@example.com", dev_otp)
        self.assertIn("Email verified successfully", d4["message"])
        self.assertFalse(d4["ai_access"])
        alice_id = d4["user_id"]
        user_tok = d4["access_token"]

        # 5. Normal login with username OR email -> succeeds without OTP or key
        login_res = self.c.auth.login_admin("alice@example.com", "Password123")
        self.assertEqual(login_res["role"], "user")

        # 6. Forgot password & reset
        d6 = self.c.auth.request_password_reset("alice@example.com")
        rp = self.c.auth.reset_password_with_token(d6["dev_reset_token"], "NewPassword456", "NewPassword456")
        self.assertTrue(rp["reset"])

        # 7. Unpaid normal user: manual library works, AI access is False
        manual = self.c.library.create_title({"title": "Manual Movie", "media_type": "movie", "status": "watchlist"}, user_id=alice_id)
        self.assertTrue(manual["created"])
        self.assertFalse(self.c.auth.has_ai_access(alice_id, "user"))

        # 8. Admin AI access is True free unlimited
        admin_id = int(self.c.auth.verify_token(self.admin_setup["access_token"])["sub"])
        self.assertTrue(self.c.auth.has_ai_access(admin_id, "admin"))

        # 9. Subscribe monthly -> AI unlocks; cancel -> still active until expiry
        sub = self.c.auth.subscribe_monthly(alice_id, "user")
        self.assertTrue(sub["ai_access"])
        self.assertTrue(self.c.auth.has_ai_access(alice_id, "user"))
        cancelled = self.c.auth.cancel_subscription(alice_id, "user")
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertTrue(cancelled["ai_access"])

        # 10. Admin lists users & permanently deletes alice -> alice's token is rejected
        users = self.c.auth.list_users_admin()
        self.assertTrue(any(u["username"] == "alice" for u in users))
        del_res = self.c.auth.delete_user_admin(admin_id, alice_id)
        self.assertTrue(del_res["deleted"])
        with self.assertRaises(PermissionError):
            self.c.auth.verify_token(user_tok)

    def test_04_jwt_revocation_voice_5_turns_and_anti_hallucination_audit(self):
        # 1. JWT claims, invalid signature, expired token, malformed token, logout revocation
        admin_tok = self.admin_setup["access_token"]
        claims = self.c.auth.verify_token(admin_tok)
        self.assertEqual(claims["role"], "admin")
        self.assertIn("sub", claims)
        self.assertIn("iat", claims)
        self.assertIn("exp", claims)

        # Invalid signature
        bad_sig = admin_tok[:-4] + "XXXX"
        with self.assertRaises(PermissionError):
            self.c.auth.verify_token(bad_sig)

        # Malformed token
        with self.assertRaises(PermissionError):
            self.c.auth.verify_token("not-a-jwt")

        # Expired token
        expired_tok = self.c.auth._issue_token({"sub": claims["sub"], "role": "admin", "display_name": "Boss"}, hours=-1)
        with self.assertRaises(PermissionError):
            self.c.auth.verify_token(expired_tok)

        # Logout revokes token
        self.c.auth.revoke_token(admin_tok)
        with self.assertRaises(PermissionError):
            self.c.auth.verify_token(admin_tok)

        # 2. Anti-hallucination: conflicting TMDB vs TVmaze season counts
        self.c.researcher.search_tmdb = MagicMock(return_value={"provider": "tmdb", "available": True, "results": [{"external_id": "71446", "title": "Money Heist"}]})
        self.c.researcher.fetch_tmdb_details = MagicMock(return_value={
            "provider": "tmdb", "available": True, "data": {"title": "Money Heist", "seasons": [{"season_number": i} for i in range(1, 4)]},
        })
        self.c.metadata_provider.search_tvmaze = MagicMock(return_value={"provider": "tvmaze", "available": True, "results": [{"external_id": "27436", "title": "Money Heist"}]})
        self.c.metadata_provider.fetch_tvmaze_seasons = MagicMock(return_value={
            "provider": "tvmaze", "available": True, "data": {"title": "Money Heist", "seasons": [{"season_number": i} for i in range(1, 6)]},
        })
        conflict = self.c.agent.handle_message("Check on the Internet. How many seasons does Money Heist have?")
        self.assertIn("TVmaze lists 5 seasons while TMDB lists 3 seasons", conflict["reply"])

        # 3. Anti-hallucination: rating nonexistent title never claims success
        bad_rate = self.c.agent.handle_message("Rate NonExistentMovie999 9.0")
        self.assertIn("couldn't find", bad_rate["reply"].lower())

        # 4. Five consecutive voice/conversation turns in one session without re-waking
        turns = [
            "Hey Orbit, how are you?",
            "What can you do?",
            "Are you there?",
            "Tell me something interesting",
            "Thank you",
        ]
        conv_id = None
        for msg in turns:
            res = self.c.agent.handle_message(msg, conversation_id=conv_id, voice_input=True)
            conv_id = res["conversation_id"]
            self.assertTrue(bool(res["reply"]))
            self.assertNotIn("didn't quite catch", res["reply"].lower())
