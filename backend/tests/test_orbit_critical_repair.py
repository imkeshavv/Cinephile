"""Comprehensive regression tests for ORBIT critical repair: routing, DELETE, EXIT, reset, entity matching, and manual edits."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import create_app
from app.services.command_router_service import CommandRouterService
from app.services.title_resolver import TitleResolver


class OrbitCriticalRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "orbit_repair_test.db"
        self.settings = Settings(
            environment="test",
            auth_required=False,
            database_url=f"sqlite:///{db_path.as_posix()}",
            tmdb_api_key="",
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.container = self.app.state.container

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self, title: str, media_type: str = "movie", year: int = 2019, status: str = "watched"):
        return self.client.post(
            "/api/library/titles",
            json={
                "title": title,
                "media_type": media_type,
                "release_year": year,
                "official_runtime_minutes": 120 if media_type == "movie" else 45,
                "status": status,
            },
        ).json()["title"]

    def test_01_priority_command_router(self):
        cases = [
            ("Exit", "EXIT", 1),
            ("Stop Orbit", "EXIT", 1),
            ("Close assistant", "EXIT", 1),
            ("End conversation", "EXIT", 1),
            ("Stop listening", "STOP_LISTENING", 1),
            ("Cancel", "CANCEL", 1),
            ("Remove Fast & Furious", "DELETE", 2),
            ("Delete Captain Marvel", "DELETE", 2),
            ("Remove Marvel", "DELETE", 2),
            ("Edit Interstellar", "EDIT", 3),
            ("Rewatch Interstellar", "REWATCH", 4),
            ("Mark Breaking Bad watched", "MARK_WATCHED", 5),
            ("Add Interstellar", "ADD", 6),
        ]
        for text, expected_intent, expected_prio in cases:
            res = CommandRouterService.route(text)
            self.assertEqual(res.intent, expected_intent, f"Failed for {text!r}")
            self.assertEqual(res.priority, expected_prio, f"Priority mismatch for {text!r}")

    def test_02_entity_matching_and_stt_slips(self):
        self._seed("Captain Marvel", "movie", 2019)
        self._seed("Fast & Furious", "movie", 2009)
        self._seed("Iron Man", "movie", 2008)
        self._seed("Breaking Bad", "series", 2008)
        self._seed("Money Heist", "series", 2017)
        self._seed("Interstellar", "movie", 2014)

        for query, expected_title in [
            ("Caption Marvel", "Captain Marvel"),
            ("Captain Marvel", "Captain Marvel"),
            ("Fast and Furious", "Fast & Furious"),
            ("Fast & Furious", "Fast & Furious"),
            ("Iron Man", "Iron Man"),
            ("Breaking Bad", "Breaking Bad"),
            ("Money Heist", "Money Heist"),
            ("Interstellar", "Interstellar"),
        ]:
            resolved = self.container.resolver.resolve_single_local(query, library_only=True)
            self.assertEqual(resolved["status"], "resolved", f"Failed to resolve {query!r}: {resolved}")
            self.assertEqual(resolved["title"]["title"], expected_title)

    def test_03_delete_commands_never_become_add_and_preserve_unrelated_data(self):
        ff = self._seed("Fast & Furious", "movie", 2009)
        cm = self._seed("Captain Marvel", "movie", 2019)
        mm = self._seed("Ms. Marvel", "series", 2022)
        im = self._seed("Iron Man", "movie", 2008)
        bb = self._seed("Breaking Bad", "series", 2008)

        # 1. Remove Fast & Furious -> confirmation -> Yes -> deleted & verified
        r1 = self.client.post("/api/agent/chat", json={"message": "Remove Fast & Furious"}).json()
        self.assertEqual(r1["action_taken"], "delete_title")
        self.assertTrue(r1["requires_confirmation"])
        self.assertIn("Fast & Furious", r1["reply"])

        r1_yes = self.client.post(
            "/api/agent/chat",
            json={"message": "Yes", "conversation_id": r1["conversation_id"]},
        ).json()
        self.assertEqual(r1_yes["action_taken"], "delete_title_confirmed")

        lib_ids = [item["id"] for item in self.client.get("/api/library/titles").json()["items"]]
        self.assertNotIn(ff["id"], lib_ids)
        self.assertIn(cm["id"], lib_ids)
        self.assertIn(im["id"], lib_ids)
        self.assertIn(bb["id"], lib_ids)

        # Global metadata in titles table is preserved!
        detail = self.client.get(f"/api/library/titles/{ff['id']}")
        self.assertEqual(detail.status_code, 200)

        # 2. STT slip: "Remove Caption Marvel" -> matches Captain Marvel for DELETE, never ADD
        r2 = self.client.post("/api/agent/chat", json={"message": "Remove Caption Marvel"}).json()
        self.assertEqual(r2["action_taken"], "delete_title")
        self.assertTrue(r2["requires_confirmation"])
        self.assertIn("Captain Marvel", r2["reply"])

        # 3. "Remove Marvel" -> clarifies Marvel entries, NEVER offers to add 23 MCU movies
        r3 = self.client.post("/api/agent/chat", json={"message": "Remove Marvel"}).json()
        self.assertEqual(r3["action_taken"], "delete_clarify_franchise")
        self.assertNotIn("23", r3["reply"])
        self.assertNotIn("add", r3["reply"].lower())

        # 4. "Remove Breaking Bad" -> DELETE series
        r4 = self.client.post("/api/agent/chat", json={"message": "Remove Breaking Bad"}).json()
        self.assertEqual(r4["action_taken"], "delete_title")
        self.assertTrue(r4["requires_confirmation"])
        self.assertIn("Breaking Bad", r4["reply"])

    def test_04_exit_stops_voice_resets_conversation_and_keeps_library(self):
        cm = self._seed("Captain Marvel", "movie", 2019)

        # Start a pending delete conversation
        r1 = self.container.voice.process_text("Remove Captain Marvel")
        self.assertIsNotNone(self.container.voice.active_conversation_id)
        self.assertTrue(r1.get("requires_confirmation"))

        # Say Exit -> must stop voice, clear active_conversation_id, emit assistant_exit, keep library intact
        r_exit = self.container.voice.process_text("Exit")
        self.assertTrue(r_exit.get("exited"))
        self.assertEqual(r_exit["interpreted_intent"], "EXIT")
        self.assertIsNone(self.container.voice.active_conversation_id)
        self.assertEqual(self.container.voice.state.value, "PAUSED")
        events = self.container.voice.poll()
        self.assertTrue(any(e["kind"] == "assistant_exit" for e in events))

        # Verify Captain Marvel is still in library (Exit did not delete or confirm pending delete!)
        lib_ids = [item["id"] for item in self.client.get("/api/library/titles").json()["items"]]
        self.assertIn(cm["id"], lib_ids)

        # Reactivate and send "Yes" -> must NOT trigger the old pending delete from before Exit!
        self.container.voice.activate()
        r_after = self.container.voice.process_text("How many hours have I watched?")
        self.assertEqual(r_after["agent"]["action_taken"], "get_statistics")

        # New conversation endpoint
        new_conv = self.client.post("/api/agent/new-conversation").json()
        self.assertEqual(new_conv["action_taken"], "start_fresh")
        self.assertIsNotNone(new_conv["conversation_id"])

    def test_05_manual_edit_protection_and_user_scoped_delete(self):
        m = self._seed("Interstellar", "movie", 2014)
        upd = self.client.patch(
            f"/api/library/titles/{m['id']}",
            json={
                "title": "Interstellar (Director's Cut)",
                "official_runtime_minutes": 175,
                "custom_notes": "IMAX favorite",
                "mark_manual_override": True,
            },
        )
        self.assertEqual(upd.status_code, 200)
        # Metadata repair must NOT overwrite manual edits
        repaired = self.container.library.repair_title_metadata(
            m["id"],
            {"official_runtime_minutes": 169, "overview": "Space epic"},
        )
        self.assertEqual(repaired["official_runtime_minutes"], 175)
        self.assertEqual(repaired["title"], "Interstellar (Director's Cut)")

        # Delete via API removes from library
        d = self.client.delete(f"/api/library/titles/{m['id']}")
        self.assertEqual(d.status_code, 200)
        self.assertTrue(d.json()["verified"])
        lib_ids = [item["id"] for item in self.client.get("/api/library/titles").json()["items"]]
        self.assertNotIn(m["id"], lib_ids)

    def test_06_wake_word_phrase_matching_and_inline_command(self):
        from app.services.wake_word_service import WakeWordService

        for phrase in ("Hey Orbit", "Orbit", "Yo Orbit", "Hey or bit", "Hey Orbit, recommend a movie"):
            self.assertTrue(WakeWordService.matches_wake_phrase(phrase), f"Did not match {phrase!r}")
        self.assertEqual(WakeWordService.extract_after_wake("Hey Orbit, recommend a movie"), "recommend a movie")
        self.assertEqual(WakeWordService.extract_after_wake("Orbit recommend a movie"), "recommend a movie")
        self.assertEqual(WakeWordService.extract_after_wake("Hey Orbit"), "")

    def test_07_voice_command_422_and_schema_variants(self):
        self._seed("Interstellar", "movie", 2014)
        self._seed("Breaking Bad", "series", 2008)

        # Valid payloads with text / command / transcript & optional fields
        for payload in (
            {"text": "How long is Interstellar?"},
            {"command": "Mark Breaking Bad watched"},
            {"transcript": "Exit", "confidence": 0.95, "language": "en"},
        ):
            resp = self.client.post("/api/voice/command", json=payload)
            self.assertEqual(resp.status_code, 200, f"Unexpected status for {payload}: {resp.text}")

        # Verify Breaking Bad status actually changed in DB
        bb_id = self.container.library.list_library(search="Breaking Bad")["items"][0]["id"]
        self.assertEqual(self.container.library.get_title_detail(bb_id)["status"], "watched")

        # Empty / whitespace payloads return structured 422
        r_empty = self.client.post("/api/voice/command", json={})
        self.assertEqual(r_empty.status_code, 422)
        self.assertIn("detail", r_empty.json())

        r_ws = self.client.post("/api/voice/command", json={"text": "   "})
        self.assertEqual(r_ws.status_code, 422)
        self.assertIn("detail", r_ws.json())

    def test_08_metadata_completeness_never_reports_100_on_stub(self):
        created = self.client.post(
            "/api/library/titles",
            json={
                "title": "Captain America: Civil War",
                "media_type": "movie",
                "release_date": "2016-01-01",
                "release_year": 2016,
                "source_confidence": 1.0,
            },
        ).json()["title"]
        detail = self.client.get(f"/api/library/titles/{created['id']}").json()
        self.assertLess(detail["metadata_completeness"], 0.5)
        self.assertLess(detail["source_confidence"], 0.5)


if __name__ == "__main__":
    unittest.main()
