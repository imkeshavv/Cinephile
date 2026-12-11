"""Tests for ORBIT WatchingTimeEngine, ExcelReportGenerator, Pending status, and AuthService."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from app.config import Settings
from app.container import ServiceContainer


class OrbitWatchingTimeAndExcelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            auth_required=True,
            jwt_secret="test-secret",
            database_url=f"sqlite:///{(tmp_path / 'wt_test.db').as_posix()}",
            exports_dir=tmp_path / "exports",
            backups_dir=tmp_path / "backups",
        )
        self.c = ServiceContainer(settings)

    def tearDown(self):
        self.tmp.cleanup()

    def test_watching_time_seconds_first_watch_and_rewatch(self):
        m = self.c.library.create_title({
            "media_type": "movie",
            "title": "Inception",
            "release_year": 2010,
            "official_runtime_minutes": 148,
            "status": "plan_to_watch",
        })["title"]
        # First watch (148 min = 8880 sec)
        s1 = self.c.history.record_session(title_id=m["id"], actual_seconds_watched=8880)
        self.assertEqual(s1["status"], "recorded")

        # Second watch without confirm_rewatch should ask
        ask = self.c.history.record_session(title_id=m["id"], actual_seconds_watched=8880)
        self.assertEqual(ask["status"], "needs_rewatch_confirmation")

        # Confirmed rewatch (8880 sec)
        s2 = self.c.history.record_session(title_id=m["id"], actual_seconds_watched=8880, confirm_rewatch=True)
        self.assertEqual(s2["status"], "recorded")

        wt = self.c.watching_time.get_summary()
        self.assertEqual(wt["movies"]["first_watch_seconds"], 8880)
        self.assertEqual(wt["movies"]["rewatch_seconds"], 8880)
        self.assertEqual(wt["movies"]["total_seconds"], 17760)
        self.assertEqual(wt["overall"]["overall_entertainment_seconds"], 17760)

    def test_pending_status_and_excel_9_sheets(self):
        self.c.library.create_title({
            "media_type": "series",
            "title": "Stranger Things",
            "release_year": 2016,
            "status": "pending",
            "in_pending": True,
            "seasons": [{"season_number": 1, "name": "Season 1", "episodes": [{"season_number": 1, "episode_number": 1, "name": "Chapter One", "runtime_minutes": 48}]}],
        })
        pending = self.c.library.list_library(pending_only=True)
        self.assertEqual(pending["total"], 1)

        xl = self.c.excel_gen.generate_excel()
        wb = load_workbook(xl["file_path"])
        self.assertEqual(
            wb.sheetnames,
            ["Movies", "Web Series", "TV Shows", "Seasons", "Episodes", "Viewing Sessions", "Watchlist", "Pending", "Analytics"],
        )

    def test_auth_admin_and_guest_isolation(self):
        self.assertFalse(self.c.auth.is_admin_configured())
        admin = self.c.auth.setup_admin("admin", "supersecret123", "Boss")
        self.assertEqual(admin["role"], "admin")
        self.assertTrue(self.c.auth.is_admin_configured())

        guest = self.c.auth.login_guest("Boss")
        self.assertEqual(guest["role"], "guest")
        verified = self.c.auth.verify_token(guest["access_token"])
        self.assertEqual(verified["role"], "guest")
