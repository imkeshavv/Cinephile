"""Comprehensive automated acceptance test suite covering all 24 Cinephile OS workflows."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.config import Settings
from app.main import create_app


class CinephileOSAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            database_url=f"sqlite:///{(tmp_path / 'test_cinephile.db').as_posix()}",
            exports_dir=tmp_path / "exports",
            backups_dir=tmp_path / "backups",
            tmdb_api_key="",
            omdb_api_key="",
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_movie(self, title: str, year: int, runtime: int, genres: list[str], director: str, status="plan_to_watch", themes=None):
        resp = self.client.post(
            "/api/library/titles",
            json={
                "media_type": "movie",
                "title": title,
                "release_year": year,
                "official_runtime_minutes": runtime,
                "genres": genres,
                "themes": themes or [],
                "credits": [{"name": director, "role_type": "director"}],
                "status": status,
            },
        )
        self.assertEqual(resp.status_code, 200)
        return resp.json()["title"]

    def _seed_series(self, title: str, year: int, episodes: list[dict]):
        resp = self.client.post(
            "/api/library/titles",
            json={
                "media_type": "series",
                "title": title,
                "release_year": year,
                "genres": ["Animation", "Sci-Fi"],
                "seasons": [{"season_number": 1, "name": "Season 1", "episodes": episodes}],
                "status": "plan_to_watch",
            },
        )
        self.assertEqual(resp.status_code, 200)
        return resp.json()["title"]

    def test_01_health_and_dashboard_and_provider_status(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        dash = self.client.get("/api/dashboard").json()
        self.assertEqual(dash["agent_status"]["status"], "ready")
        self.assertIn("total_movies_watched", dash["kpis"])
        prov = self.client.get("/api/settings/providers").json()["providers"]
        self.assertFalse(prov["tmdb"]["configured"])

    def test_02_movie_crud_duplicate_detection_and_manual_override_lock(self):
        m1 = self._seed_movie("Inception", 2010, 148, ["Sci-Fi", "Thriller"], "Christopher Nolan")
        # Duplicate prevention
        dup = self.client.post(
            "/api/library/titles",
            json={"media_type": "movie", "title": "Inception", "release_year": 2010},
        ).json()
        self.assertTrue(dup["duplicate"])
        self.assertEqual(dup["title"]["id"], m1["id"])
        # Detail page + manual override protection
        upd = self.client.patch(
            f"/api/library/titles/{m1['id']}",
            json={"official_runtime_minutes": 150, "mark_manual_override": True},
        ).json()
        self.assertEqual(upd["official_runtime_minutes"], 150)
        self.assertIn("official_runtime_minutes", upd["manual_overrides"])

    def test_03_partial_session_completion_and_rewatch_rules(self):
        m = self._seed_movie("Interstellar", 2014, 169, ["Sci-Fi", "Drama"], "Christopher Nolan")
        # Partial session (40 min) -> in_progress, NOT watched, NOT rewatch
        p = self.client.post(
            "/api/history/sessions",
            json={"title_id": m["id"], "actual_minutes_watched": 40, "is_partial": True},
        ).json()
        self.assertEqual(p["status"], "recorded")
        self.assertEqual(p["viewing_event"]["status"], "in_progress")

        # Complete viewing -> original watch (rewatch_count == 0)
        c = self.client.post(
            "/api/history/sessions",
            json={"title_id": m["id"], "actual_minutes_watched": 129, "complete_event": True},
        ).json()
        self.assertEqual(c["viewing_event"]["status"], "completed")
        self.assertIsNone(c["rewatch_record"])
        detail = self.client.get(f"/api/library/titles/{m['id']}").json()
        self.assertEqual(detail["viewing_summary"]["total_completed_viewings"], 1)
        self.assertEqual(detail["viewing_summary"]["rewatch_count"], 0)
        self.assertEqual(detail["viewing_summary"]["total_sessions"], 2)

        # Editing an existing session MUST NOT create a rewatch
        sess_id = c["session"]["id"]
        self.client.patch(f"/api/history/sessions/{sess_id}", json={"notes": "Watched in IMAX"})
        detail_after_edit = self.client.get(f"/api/library/titles/{m['id']}").json()
        self.assertEqual(detail_after_edit["viewing_summary"]["rewatch_count"], 0)

        # Ambiguous second watch prompts confirmation
        ambig = self.client.post(
            "/api/history/sessions",
            json={"title_id": m["id"], "complete_event": True, "confirm_rewatch": False},
        ).json()
        self.assertEqual(ambig["status"], "needs_rewatch_confirmation")

        # Confirmed rewatch increments rewatch_count to 1 without duplicating title
        rw = self.client.post(
            "/api/history/sessions",
            json={"title_id": m["id"], "complete_event": True, "confirm_rewatch": True},
        ).json()
        self.assertIsNotNone(rw["rewatch_record"])
        detail_rw = self.client.get(f"/api/library/titles/{m['id']}").json()
        self.assertEqual(detail_rw["viewing_summary"]["rewatch_count"], 1)
        self.assertEqual(detail_rw["viewing_summary"]["total_completed_viewings"], 2)

    def test_04_series_multi_episode_session_and_remaining_runtime(self):
        s = self._seed_series(
            "Arcane",
            2021,
            [
                {"season_number": 1, "episode_number": 1, "name": "Welcome to the Playground", "runtime_minutes": 43},
                {"season_number": 1, "episode_number": 2, "name": "Some Mysteries Are Better Left Unsolved", "runtime_minutes": 40},
                {"season_number": 1, "episode_number": 3, "name": "The Base Violence Necessary for Change", "runtime_minutes": 44},
                {"season_number": 1, "episode_number": 4, "name": "Happy Progress Day!", "runtime_minutes": None},
            ],
        )
        # Watch episodes 1 and 2 in ONE viewing session via natural language!
        nat = self.client.post(
            "/api/history/natural",
            json={"command": "I watched episodes 1 and 2 of Arcane last night."},
        ).json()
        self.assertEqual(nat["status"], "recorded")
        self.assertEqual(nat["session"]["episodes_watched_count"], 2)

        rt = self.client.get(f"/api/intelligence/runtime/{s['id']}").json()
        self.assertEqual(rt["episodes_watched"], 2)
        self.assertEqual(rt["viewing_session_count"], 1)  # Episode count (2) != Session count (1)!
        self.assertEqual(rt["remaining_unwatched_exact_minutes"], 44)  # Excludes unknown ep 4 from exact total
        self.assertTrue(rt["remaining_includes_estimate"])

    def test_05_csv_bulk_import_with_duplicate_detection(self):
        csv_data = (
            "title,media_type,year,watched_at,minutes,rating\n"
            "Blade Runner 2049,movie,2017,2025-05-10,164,9.5\n"
            "Arrival,movie,2016,2025-05-12,116,9.0\n"
        ).encode("utf-8")
        prev1 = self.client.post(
            "/api/imports/bulk/preview",
            files={"file": ("history.csv", io.BytesIO(csv_data), "text/csv")},
        ).json()
        self.assertEqual(prev1["total_items"], 2)
        self.assertEqual(prev1["duplicate_count"], 0)
        c1 = self.client.post("/api/imports/bulk/commit", json={"job_id": prev1["job_id"]}).json()
        self.assertEqual(c1["imported"], 2)

        # Re-importing same CSV detects duplicates safely
        prev2 = self.client.post(
            "/api/imports/bulk/preview",
            files={"file": ("history.csv", io.BytesIO(csv_data), "text/csv")},
        ).json()
        self.assertEqual(prev2["duplicate_count"], 2)
        c2 = self.client.post("/api/imports/bulk/commit", json={"job_id": prev2["job_id"]}).json()
        self.assertEqual(c2["imported"], 0)
        self.assertEqual(c2["skipped_duplicates"], 2)

    def test_06_cinema_dna_recommendations_and_franchises(self):
        d1 = self._seed_movie("Dune", 2021, 155, ["Sci-Fi", "Adventure"], "Denis Villeneuve", themes=["destiny", "ecology"])
        d2 = self._seed_movie("Dune: Part Two", 2024, 166, ["Sci-Fi", "Adventure"], "Denis Villeneuve", themes=["destiny", "power"])
        unwatched_horror = self._seed_movie("Unwatched Horror", 2023, 95, ["Horror"], "Unknown Director", status="plan_to_watch")

        # Mark only Dune watched & rated 9.5; leave Dune Part Two & Unwatched Horror unwatched
        self.client.post("/api/history/sessions", json={"title_id": d1["id"], "complete_event": True})
        self.client.put(f"/api/library/titles/{d1['id']}/rating", json={"rating": 9.5})
        self.client.patch(f"/api/library/titles/{d1['id']}", json={"is_favorite": True})

        # Link franchise relationship
        self.client.post(
            "/api/intelligence/relationships",
            json={
                "source_title_id": d1["id"],
                "target_title_id": d2["id"],
                "relationship_type": "sequel",
                "franchise_name": "Dune Saga",
                "release_order": 1,
                "chronological_order": 1,
                "franchise_order": 1,
            },
        )

        # Cinema DNA MUST exclude unwatched horror
        dna = self.client.get("/api/intelligence/dna").json()
        self.assertEqual(dna["based_on_watched_count"], 1)
        dna_genres = [g["genre"] for g in dna["frequently_watched_genres"]]
        self.assertIn("Sci-Fi", dna_genres)
        self.assertNotIn("Horror", dna_genres)

        # Recommendations exclude already watched Dune, rank Dune: Part Two high
        recs = self.client.get("/api/intelligence/recommendations").json()["recommendations"]
        rec_titles = [r["title"] for r in recs]
        self.assertNotIn("Dune", rec_titles)
        self.assertIn("Dune: Part Two", rec_titles)

        # Franchise tracker shows Dune Saga with 50% progress
        franchises = self.client.get("/api/intelligence/franchises?order_by=release").json()["franchises"]
        self.assertEqual(franchises[0]["franchise_name"], "Dune Saga")
        self.assertEqual(franchises[0]["watched_titles"], 1)
        self.assertEqual(franchises[0]["total_titles"], 2)

    def test_07_pdf_report_excludes_unwatched_and_is_valid_pdf(self):
        w = self._seed_movie("Watched Classic", 1999, 136, ["Sci-Fi"], "Lana Wachowski")
        self.client.post("/api/history/sessions", json={"title_id": w["id"], "complete_event": True})
        self._seed_movie("Unwatched Watchlist Item", 2024, 120, ["Drama"], "Someone", status="watchlist")

        pdf_res = self.client.post(
            "/api/reports/generate",
            json={"report_type": "watched_movies", "page_size": "A4", "include_ratings": True},
        ).json()
        self.assertEqual(pdf_res["item_count"], 1)
        dl = self.client.get(pdf_res["download_url"])
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.content.startswith(b"%PDF"))

        reader = PdfReader(io.BytesIO(dl.content))
        full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("Watched Classic", full_text)
        self.assertNotIn("Unwatched Watchlist Item", full_text)

    def test_08_ai_agent_actions_pdf_stats_and_destructive_confirmation(self):
        # 1. Agent adds movie
        r1 = self.client.post("/api/agent/chat", json={"message": "Add Tenet to my library."}).json()
        self.assertEqual(r1["action_taken"], "import_title")

        # 2. Agent reports viewing statistics
        r2 = self.client.post("/api/agent/chat", json={"message": "How many hours have I watched this year?"}).json()
        self.assertEqual(r2["action_taken"], "get_statistics")

        # 3. Agent generates PDF
        r3 = self.client.post("/api/agent/chat", json={"message": "Make a PDF of my complete cinema history."}).json()
        self.assertEqual(r3["action_taken"], "generate_pdf_report")
        self.assertIn("export_id", r3["data"])

        # 4. Agent requires confirmation before deleting Tenet
        r4 = self.client.post("/api/agent/chat", json={"message": "Delete Tenet from my library."}).json()
        self.assertTrue(r4["requires_confirmation"])
        token = r4["confirmation_token"]
        self.assertIsNotNone(token)

        # Confirm deletion
        conf = self.client.post("/api/agent/confirm", json={"confirmation_token": token, "approved": True}).json()
        self.assertEqual(conf["status"], "confirmed")

        # 5. Activity log records all actions
        actions = self.client.get("/api/agent/actions").json()["actions"]
        action_names = [a["action_name"] for a in actions]
        self.assertIn("import_title", action_names)
        self.assertIn("get_statistics", action_names)
        self.assertIn("generate_pdf_report", action_names)
        self.assertIn("delete_title", action_names)


if __name__ == "__main__":
    unittest.main()
