import json
import tempfile
import unittest
from pathlib import Path

from app.config import Settings
from app.main import create_app


class MediaTypeDisambiguationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        settings = Settings(
            environment="test",
            database_url=f"sqlite:///{(root / 'test.db').as_posix()}",
            exports_dir=root / "exports",
            backups_dir=root / "backups",
            tmdb_api_key="",
            omdb_api_key="",
        )
        self.app = create_app(settings)
        self.agent = self.app.state.container.agent
        self.library = self.app.state.container.library

    def tearDown(self):
        self.temp.cleanup()

    def _seed(self, title: str, media_type: str, year: int):
        return self.library.create_title(
            {"title": title, "media_type": media_type, "release_year": year, "status": "plan_to_watch"}
        )["title"]

    def _chat(self, message: str, conversation_id: int | None = None):
        return self.agent.handle_message(message, conversation_id=conversation_id)

    def test_unspecified_add_waits_for_media_type_then_adds_series(self):
        first = self._chat("Add The Bear")
        self.assertIn("movie, a TV/web series, or anime", first["reply"])
        self.assertEqual(first["action_taken"], "clarify_add_media_type")

        follow_up = self._chat("TV show", first["conversation_id"])
        self.assertEqual(follow_up["action_taken"], "import_title")
        self.assertEqual(follow_up["data"]["title"]["media_type"], "series")

    def test_explicit_tv_destination_adds_series_without_clarification(self):
        result = self._chat("Add Game of Thrones to TV shows")
        self.assertEqual(result["action_taken"], "import_title")
        self.assertEqual(result["data"]["title"]["media_type"], "series")

    def test_duplicate_movie_and_series_names_prompt_before_delete(self):
        movie = self._seed("Dune", "movie", 2021)
        self._seed("Dune", "series", 2000)

        first = self._chat("Delete Dune")
        self.assertIn("Dune (movie, 2021)", first["reply"])
        self.assertIn("Dune (series, 2000)", first["reply"])
        self.assertFalse(first["requires_confirmation"])

        follow_up = self._chat("movie", first["conversation_id"])
        self.assertTrue(follow_up["requires_confirmation"])
        pending = follow_up["data"]["pending_action"]
        params = json.loads(pending["parameters_json"])
        self.assertEqual(params["title_id"], movie["id"])
        self.assertEqual(params["media_type"], "movie")

    def test_untyped_add_can_be_cancelled_without_mutating_library(self):
        first = self._chat("Add Severance")
        cancelled = self._chat("cancel", first["conversation_id"])
        self.assertIn("cancelled", cancelled["reply"].lower())
        self.assertEqual(self.app.state.container.resolver.find_local_matches("Severance"), [])


if __name__ == "__main__":
    unittest.main()
