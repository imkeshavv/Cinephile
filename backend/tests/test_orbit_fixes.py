"""Mandatory automated tests for ORBIT viewing workflows, 10+ seasons, episode tracking, PDF, and voice."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from pypdf import PdfReader

from app.config import Settings
from app.container import ServiceContainer
from app.services.audio_service import AudioService
from app.services.speech_recognition_service import SpeechRecognitionService
from app.services.voice_assistant import VoiceAssistant, VoiceState
from app.services.wake_word_service import WakeWordService


def _mock_tmdb_search(query: str, media_type: str | None = None):
    q = query.strip().lower()
    movies = [
        {"provider": "tmdb", "external_id": "14337", "media_type": "movie", "title": "Primer", "original_title": "Primer", "release_date": "2004-10-08", "release_year": 2004, "poster_url": "https://img/primer.jpg"},
        {"provider": "tmdb", "external_id": "27205", "media_type": "movie", "title": "Inception", "original_title": "Inception", "release_date": "2010-07-16", "release_year": 2010, "poster_url": "https://img/inc.jpg"},
        {"provider": "tmdb", "external_id": "438631", "media_type": "movie", "title": "Dune", "original_title": "Dune", "release_date": "2021-10-22", "release_year": 2021, "poster_url": "https://img/dune2021.jpg"},
        {"provider": "tmdb", "external_id": "414906", "media_type": "movie", "title": "The Batman", "original_title": "The Batman", "release_date": "2022-03-04", "release_year": 2022, "poster_url": "https://img/batman2022.jpg"},
        {"provider": "tmdb", "external_id": "268", "media_type": "movie", "title": "The Batman", "original_title": "The Batman", "release_date": "1989-06-23", "release_year": 1989, "poster_url": "https://img/batman1989.jpg"},
    ]
    series = [
        {"provider": "tmdb", "external_id": "66732", "media_type": "series", "title": "Stranger Things", "original_title": "Stranger Things", "release_date": "2016-07-15", "release_year": 2016, "poster_url": "https://img/st.jpg"},
        {"provider": "tmdb", "external_id": "1399", "media_type": "series", "title": "Game of Thrones", "original_title": "Game of Thrones", "release_date": "2011-04-17", "release_year": 2011, "poster_url": "https://img/got.jpg"},
        {"provider": "tmdb", "external_id": "99901", "media_type": "series", "title": "Dune", "original_title": "Dune", "release_date": "2000-12-03", "release_year": 2000, "poster_url": "https://img/dune2000.jpg"},
        {"provider": "tmdb", "external_id": "549", "media_type": "series", "title": "Law & Order", "original_title": "Law & Order", "release_date": "1990-09-13", "release_year": 1990, "poster_url": "https://img/lo.jpg"},
    ]
    pool = movies if media_type == "movie" else (series if media_type in ("series", "anime") else movies + series)
    matched = [m for m in pool if q in m["title"].lower()]
    return {"provider": "tmdb", "available": True, "results": matched}


def _mock_tmdb_details(external_id: str, media_type: str):
    if external_id == "14337":
        return {"provider": "tmdb", "available": True, "data": {"media_type": "movie", "title": "Primer", "release_year": 2004, "official_runtime_minutes": 77, "genres": ["Sci-Fi", "Thriller"], "credits": [{"name": "Shane Carruth", "role_type": "director"}], "external_ids": {"tmdb": "14337"}}}
    if external_id == "27205":
        return {"provider": "tmdb", "available": True, "data": {"media_type": "movie", "title": "Inception", "release_year": 2010, "official_runtime_minutes": 148, "genres": ["Sci-Fi", "Action"], "credits": [{"name": "Christopher Nolan", "role_type": "director"}], "external_ids": {"tmdb": "27205"}}}
    if external_id == "66732":
        seasons = [
            {"season_number": n, "name": f"Season {n}", "air_date": f"20{15+n}-07-01" if n <= 5 else "2099-01-01", "episodes": [{"season_number": n, "episode_number": e, "name": f"S{n}E{e}", "runtime_minutes": 50} for e in range(1, (n % 3) + 2)]}
            for n in range(1, 7)
        ] + [{"season_number": 0, "name": "Specials", "air_date": "2017-01-01", "episodes": [{"season_number": 0, "episode_number": 1, "name": "Special 1", "runtime_minutes": 20}]}]
        return {"provider": "tmdb", "available": True, "data": {"media_type": "series", "title": "Stranger Things", "release_year": 2016, "genres": ["Sci-Fi", "Drama"], "seasons": seasons, "external_ids": {"tmdb": "66732"}}}
    if external_id == "549":
        # 12 seasons (>10) with uneven episode counts
        seasons = [
            {"season_number": n, "name": f"Season {n}", "air_date": f"{1989+n}-09-01", "episodes": [{"season_number": n, "episode_number": e, "name": f"S{n}E{e}", "runtime_minutes": 45} for e in range(1, (n % 4) + 2)]}
            for n in range(1, 13)
        ]
        return {"provider": "tmdb", "available": True, "data": {"media_type": "series", "title": "Law & Order", "release_year": 1990, "genres": ["Crime", "Drama"], "seasons": seasons, "external_ids": {"tmdb": "549"}}}
    return {"provider": "tmdb", "available": True, "data": None}


class OrbitMandatoryUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            database_url=f"sqlite:///{(root / 'orbit_upgrade.db').as_posix()}",
            exports_dir=root / "exports",
            backups_dir=root / "backups",
            tmdb_api_key="mock_tmdb_key",
            omdb_api_key="",
        )
        self.c = ServiceContainer(settings)
        self.c.researcher.search_tmdb = _mock_tmdb_search
        self.c.researcher.fetch_tmdb_details = _mock_tmdb_details

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_movie_watched_vs_watchlist_and_rewatch_workflow(self):
        # 1. Add Primer -> asks "Have you watched this movie?" -> Yes -> Confirm -> Watched (NOT Watchlist)
        r1 = self.c.agent.handle_message("Add Primer")
        self.assertIn("have you watched", r1["reply"].lower())
        r2 = self.c.agent.handle_message("Yes", conversation_id=r1["conversation_id"])
        self.assertIn("watched", r2["reply"].lower())
        r3 = self.c.agent.handle_message("Yes", conversation_id=r1["conversation_id"])
        primer = r3["data"]["title"]
        self.assertEqual(primer["status"], "watched")
        self.assertFalse(primer["in_watchlist"])

        # 2. Add Inception -> No -> Confirm -> Watchlist (NOT Watched)
        i1 = self.c.agent.handle_message("Add Inception")
        self.assertIn("have you watched", i1["reply"].lower())
        i2 = self.c.agent.handle_message("No", conversation_id=i1["conversation_id"])
        self.assertIn("watchlist", i2["reply"].lower())
        i3 = self.c.agent.handle_message("Yes", conversation_id=i1["conversation_id"])
        inc = i3["data"]["title"]
        self.assertEqual(inc["status"], "watchlist")
        self.assertTrue(inc["in_watchlist"])

        # 3. Duplicate Primer -> offers rewatch, preserves existing record
        dup = self.c.agent.handle_message("Add Primer")
        self.assertEqual(dup["action_taken"], "confirm_rewatch")
        self.c.agent.handle_message("Yes", conversation_id=dup["conversation_id"])
        self.assertEqual(self.c.library.list_library(search="Primer")["total"], 1)
        wt = self.c.watching_time.get_summary()
        self.assertEqual(wt["movies"]["first_watch_seconds"], 77 * 60)
        self.assertEqual(wt["movies"]["rewatch_seconds"], 77 * 60)

    def test_02_series_partial_seasons_hinglish_and_unreleased_protection(self):
        # Add Stranger Things (5 released + 1 upcoming + 1 special)
        r1 = self.c.agent.handle_message("Add Stranger Things")
        self.assertEqual(r1["action_taken"], "ask_series_entire_watched")
        self.assertIn("5 released seasons", r1["reply"])

        r2 = self.c.agent.handle_message("No", conversation_id=r1["conversation_id"])
        self.assertEqual(r2["action_taken"], "ask_which_seasons_watched")

        # Hinglish + STT 'sessions' -> 'seasons'
        r3 = self.c.agent.handle_message("Maine pehle 3 sessions dekhe hain", conversation_id=r1["conversation_id"])
        self.assertEqual(r3["action_taken"], "confirm_commit_series")
        r4 = self.c.agent.handle_message("Haan", conversation_id=r1["conversation_id"])
        self.assertEqual(r4["action_taken"], "series_updated")

        detail = self.c.library.get_title_detail(r4["data"]["title"]["id"])
        statuses = {s["season_number"]: s["watch_status"] for s in detail["seasons"]}
        self.assertEqual(statuses[1], "watched")
        self.assertEqual(statuses[2], "watched")
        self.assertEqual(statuses[3], "watched")
        self.assertEqual(statuses[4], "pending")
        self.assertEqual(statuses[5], "pending")
        self.assertEqual(statuses[6], "upcoming")  # Never marked watched!

        # Verify episodes in S1-S3 are watched, S4-S6 are NOT watched
        for s in detail["seasons"]:
            if s["season_number"] in (1, 2, 3):
                self.assertTrue(all(ep["watched"] for ep in s["episodes"]))
            elif s["season_number"] in (4, 5, 6):
                self.assertFalse(any(ep["watched"] for ep in s["episodes"]))

    def test_03_twelve_season_series_and_new_season_sync_preserving_progress(self):
        # 12-season series (>10)
        r1 = self.c.agent.handle_message("Add Law & Order")
        self.assertIn("12 released seasons", r1["reply"])
        self.c.agent.handle_message("Yes", conversation_id=r1["conversation_id"])
        r3 = self.c.agent.handle_message("Yes", conversation_id=r1["conversation_id"])
        tid = r3["data"]["title"]["id"]
        detail = self.c.library.get_title_detail(tid)
        self.assertEqual(len(detail["seasons"]), 12)

        # Simulate Season 13 releasing later without overwriting S1-S12 watched progress
        new_seasons = detail["seasons"] + [
            {"season_number": 13, "name": "Season 13", "air_date": "2002-09-01", "episodes": [{"season_number": 13, "episode_number": 1, "name": "New Ep", "runtime_minutes": 45}]}
        ]
        sync_res = self.c.episode_tracking.sync_new_seasons_preserving_progress(tid, new_seasons, released_numbers=list(range(1, 14)))
        self.assertEqual(sync_res["new_released_seasons"], [13])
        after = self.c.library.get_title_detail(tid)
        s_map = {s["season_number"]: s["watch_status"] for s in after["seasons"]}
        self.assertEqual(s_map[1], "watched")
        self.assertEqual(s_map[13], "pending")  # New season defaults to pending!

    def test_04_pdf_generation_with_special_chars_and_large_dataset(self):
        # Seed 25 movies including special XML chars (&, <)
        for i in range(25):
            self.c.library.create_title({"media_type": "movie", "title": f"Movie & Title #{i}", "release_year": 2000 + (i % 20), "official_runtime_minutes": 100, "status": "watched", "genres": ["Drama"]})
        # Also add a series with watched & pending seasons
        self.c.watch_status.apply_series_season_plan(
            {"media_type": "series", "title": "Law & Order", "release_year": 1990, "genres": ["Crime"], "seasons": [{"season_number": 1, "name": "S1", "episodes": [{"season_number": 1, "episode_number": 1, "name": "E1", "runtime_minutes": 45}]}, {"season_number": 2, "name": "S2", "episodes": [{"season_number": 2, "episode_number": 1, "name": "E1", "runtime_minutes": 45}]}]},
            watched_seasons=[1],
            pending_seasons=[2],
        )
        pdf_res = self.c.pdf_gen.generate_report(report_type="complete_history")
        p = Path(pdf_res["file_path"])
        self.assertTrue(p.is_file())
        raw = p.read_bytes()
        self.assertTrue(raw.startswith(b"%PDF-"))
        reader = PdfReader(str(p))
        self.assertGreaterEqual(len(reader.pages), 2)

    def test_05_voice_speech_fuzzy_and_contextual_followup(self):
        # Contextual follow-up: "Which one has the most seasons?"
        self.c.orbit_conv.remember_context(None, "last_series_list", [{"title": "Short Show", "season_count": 2}, {"title": "Law & Order", "season_count": 12}])
        fup = self.c.agent.handle_message("Which one has the most seasons?")
        self.assertIn("Law & Order", fup["reply"])
        self.assertIn("12", fup["reply"])

        # Fuzzy voice slip: "Add Primmer" -> "Boss, did you mean Primer?"
        fuzz = self.c.agent.handle_message("Add Primmer")
        self.assertIn("Primer", fuzz["reply"])

        # Voice wake/sleep & honest mic status
        audio = AudioService()
        audio.check_microphone = MagicMock(return_value={"available": False, "device_index": None, "device_name": None, "error": "No mic"})
        ww = WakeWordService()
        va = VoiceAssistant(audio_service=audio, wake_word_service=ww)
        st = va.start()
        self.assertFalse(st["hardware_listening"])
        self.assertTrue(st["manual_fallback_active"])
        self.assertEqual(va.sleep()["state"], VoiceState.SLEEPING.value)
        self.assertEqual(va.wake()["state"], VoiceState.IDLE_LISTENING.value)
