"""Mandatory tests for ORBIT ConversationStateService, Yes/No, Exit/Abort/Reset, Fast & Furious ranking, and TVmaze."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.config import Settings
from app.container import ServiceContainer
from app.services.conversation_state_service import ConversationState


def _mock_ff_tmdb_search(query: str, media_type: str | None = None):
    q = query.strip().lower()
    if "fast" in q and "furious" in q:
        if media_type == "series":
            return {"provider": "tmdb", "available": True, "results": []}
        return {
            "provider": "tmdb",
            "available": True,
            "results": [
                # Obscure 1939 film with exact string match
                {"provider": "tmdb", "external_id": "99999", "media_type": "movie", "title": "Fast and Furious", "original_title": "Fast and Furious", "release_date": "1939-10-06", "release_year": 1939, "popularity": 1.8, "vote_count": 25},
                # Modern 2001 blockbuster
                {"provider": "tmdb", "external_id": "9799", "media_type": "movie", "title": "The Fast and the Furious", "original_title": "The Fast and the Furious", "release_date": "2001-06-22", "release_year": 2001, "popularity": 85.0, "vote_count": 9600},
            ],
        }
    if "primer" in q:
        if media_type == "series":
            return {"provider": "tmdb", "available": True, "results": []}
        return {
            "provider": "tmdb",
            "available": True,
            "results": [{"provider": "tmdb", "external_id": "14337", "media_type": "movie", "title": "Primer", "original_title": "Primer", "release_date": "2004-10-08", "release_year": 2004, "popularity": 20.0, "vote_count": 2100}],
        }
    return {"provider": "tmdb", "available": True, "results": []}


def _mock_ff_tmdb_details(external_id: str, media_type: str):
    if external_id == "9799":
        return {"provider": "tmdb", "available": True, "data": {"media_type": "movie", "title": "The Fast and the Furious", "release_year": 2001, "official_runtime_minutes": 106, "genres": ["Action", "Crime"], "external_ids": {"tmdb": "9799"}}}
    if external_id == "14337":
        return {"provider": "tmdb", "available": True, "data": {"media_type": "movie", "title": "Primer", "release_year": 2004, "official_runtime_minutes": 77, "genres": ["Sci-Fi"], "external_ids": {"tmdb": "14337"}}}
    return {"provider": "tmdb", "available": True, "data": None}


class OrbitConversationStateAndMetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            database_url=f"sqlite:///{(root / 'state_test.db').as_posix()}",
            exports_dir=root / "exports",
            backups_dir=root / "backups",
            tmdb_api_key="mock_tmdb_key",
            omdb_api_key="",
        )
        self.c = ServiceContainer(settings)
        self.c.researcher.search_tmdb = _mock_ff_tmdb_search
        self.c.researcher.fetch_tmdb_details = _mock_ff_tmdb_details

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_fast_and_furious_2001_and_voice_yes_no_state_machine(self):
        # Voice input: "Add Fast and Furious" -> must pick 2001, NOT 1939!
        r1 = self.c.voice.process_text("Add Fast and Furious")
        self.assertIn("2001", r1["reply"])
        self.assertNotIn("1939", r1["reply"])

        snap = self.c.voice_session.get_full_status(self.c.voice.active_conversation_id)
        self.assertTrue(snap["waiting_for_answer"])
        self.assertEqual(snap["conversation_state"], ConversationState.WAITING_FOR_VIEWING_STATUS.value)
        self.assertEqual(snap["expected_answer_type"], "yes_no")

        # Unclear answer keeps pending state active
        unclear = self.c.voice.process_text("maybe later maybe")
        self.assertIn("watched", unclear["reply"].lower())
        self.assertTrue(self.c.conv_state.is_waiting_for_answer(self.c.voice.active_conversation_id))

        # Hinglish positive ("Haanji") -> moves to WAITING_FOR_CONFIRMATION
        r2 = self.c.voice.process_text("Haanji")
        self.assertIn("watched", r2["reply"].lower())
        snap2 = self.c.voice_session.get_full_status(self.c.voice.active_conversation_id)
        self.assertEqual(snap2["conversation_state"], ConversationState.WAITING_FOR_CONFIRMATION.value)

        # Confirmation ("Dekh chuka hoon" / "Yes") -> commits to Watched (NOT Watchlist)
        r3 = self.c.voice.process_text("Yes")
        self.assertIn("watched", r3["reply"].lower())
        self.assertFalse(self.c.conv_state.is_waiting_for_answer(self.c.voice.active_conversation_id))

        lib = self.c.library.list_library(search="Fast")
        self.assertEqual(lib["total"], 1)
        self.assertEqual(lib["items"][0]["status"], "watched")
        self.assertFalse(lib["items"][0]["in_watchlist"])

    def test_02_negative_hinglish_puts_in_watchlist_not_watched(self):
        self.c.voice.process_text("Add Primer")
        r2 = self.c.voice.process_text("Abhi nahi dekha")
        self.assertIn("watchlist", r2["reply"].lower())
        r3 = self.c.voice.process_text("Bilkul")
        self.assertIn("watchlist", r3["reply"].lower())
        lib = self.c.library.list_library(search="Primer")
        self.assertEqual(lib["items"][0]["status"], "watchlist")
        self.assertTrue(lib["items"][0]["in_watchlist"])

    def test_03_exit_abort_forget_start_fresh_preserve_permanent_db(self):
        # Seed permanent movie
        self.c.library.create_title({"media_type": "movie", "title": "Inception", "release_year": 2010, "status": "watched"})

        # Exit cancels task without modifying DB
        self.c.voice.process_text("Add Primer")
        self.assertTrue(self.c.conv_state.is_waiting_for_answer(self.c.voice.active_conversation_id))
        ex = self.c.voice.process_text("Exit")
        self.assertEqual(ex["reply"], "Voice assistant stopped. Goodbye, Boss.")
        self.assertTrue(ex.get("exited"))
        self.assertIsNone(self.c.voice.active_conversation_id)
        self.assertFalse(self.c.conv_state.is_waiting_for_answer(None))
        self.assertEqual(self.c.library.list_library(search="Primer")["total"], 0)
        self.assertEqual(self.c.library.list_library(search="Inception")["total"], 1)

        # Abort cancels unfinished operation
        self.c.voice.process_text("Add Primer")
        ab = self.c.voice.process_text("Abort")
        self.assertEqual(ab["reply"], "Task aborted, Boss.")
        self.assertFalse(self.c.conv_state.is_waiting_for_answer(self.c.voice.active_conversation_id))
        self.assertEqual(self.c.library.list_library(search="Inception")["total"], 1)

        # Forget this conversation clears context & starts fresh
        old_id = self.c.voice.active_conversation_id
        self.c.voice.process_text("Add Primer")
        fg = self.c.voice.process_text("Forget this conversation")
        self.assertEqual(fg["reply"], "Conversation context cleared, Boss. Starting fresh.")
        self.assertNotEqual(fg["agent"]["conversation_id"], old_id)
        self.assertFalse(self.c.conv_state.is_waiting_for_answer())
        self.assertEqual(self.c.library.list_library(search="Inception")["total"], 1)

        # Start fresh generates a new conversation ID
        sf = self.c.voice.process_text("Start fresh")
        self.assertNotEqual(sf["agent"]["conversation_id"], fg["agent"]["conversation_id"])
        self.assertEqual(self.c.library.list_library(search="Inception")["total"], 1)

    def test_04_metadata_provider_independent_tvmaze_fallback(self):
        self.c.researcher.search_tmdb = MagicMock(return_value={"provider": "tmdb", "available": False, "error": "timeout", "results": []})
        self.c.metadata_provider.search_tvmaze = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "results": [{"provider": "tvmaze", "external_id": "82", "media_type": "series", "title": "Game of Thrones", "release_year": 2011}],
        })
        res = self.c.metadata_provider.search_all_providers("Game of Thrones", media_type="series")
        self.assertTrue(res["available"])
        self.assertEqual(res["results"][0]["provider"], "tvmaze")
        self.assertEqual(res["results"][0]["title"], "Game of Thrones")

    def test_05_itunes_tvmaze_wikipedia_parsers_and_details(self):
        from unittest.mock import patch

        class _FakeResp:
            def __init__(self, payload):
                self._payload = payload
            def raise_for_status(self):
                return None
            def json(self):
                return self._payload

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def get(self, url, params=None):
                if "itunes.apple.com" in url:
                    return _FakeResp({
                        "results": [{
                            "trackId": 99001,
                            "trackName": "Primer",
                            "releaseDate": "2004-10-08T07:00:00Z",
                            "trackTimeMillis": 4620000,
                            "longDescription": "Two engineers invent time travel in a garage.",
                            "artworkUrl100": "https://example.com/100x100bb.jpg",
                            "primaryGenreName": "Sci-Fi & Fantasy",
                            "artistName": "Shane Carruth",
                        }]
                    })
                if "api.tvmaze.com/search/shows" in url:
                    return _FakeResp([{
                        "score": 0.95,
                        "show": {
                            "id": 17861,
                            "name": "Dark",
                            "premiered": "2017-12-01",
                            "summary": "<p>A family saga with a supernatural twist.</p>",
                            "genres": ["Drama", "Science-Fiction"],
                            "rating": {"average": 8.9},
                            "image": {"original": "https://example.com/dark.jpg"},
                        },
                    }])
                if "api.tvmaze.com/shows/17861/seasons" in url:
                    return _FakeResp([
                        {"number": 1, "name": "Season 1", "premiereDate": "2017-12-01"},
                        {"number": 2, "name": "Season 2", "premiereDate": "2019-06-21"},
                        {"number": 3, "name": "Season 3", "premiereDate": "2020-06-27"},
                    ])
                if "api.tvmaze.com/shows/17861/episodes" in url:
                    return _FakeResp([
                        {"season": 1, "number": 1, "name": "Secrets", "airdate": "2017-12-01", "runtime": 52, "summary": "<p>Ep 1</p>"},
                        {"season": 2, "number": 1, "name": "Beginnings and Endings", "airdate": "2019-06-21", "runtime": 54, "summary": "<p>Ep 1</p>"},
                        {"season": 3, "number": 1, "name": "Deja-vu", "airdate": "2020-06-27", "runtime": 60, "summary": "<p>Ep 1</p>"},
                    ])
                if "api.tvmaze.com/shows/17861" in url:
                    return _FakeResp({
                        "id": 17861,
                        "name": "Dark",
                        "premiered": "2017-12-01",
                        "summary": "<p>A family saga.</p>",
                        "genres": ["Drama"],
                        "image": {"original": "https://example.com/dark.jpg"},
                    })
                if "en.wikipedia.org" in url:
                    return _FakeResp({
                        "query": {
                            "search": [{"title": "Tumbbad (2018 film)", "snippet": "Indian <span>horror</span> film"}]
                        }
                    })
                return _FakeResp({})

        with patch("app.services.metadata_provider_service.httpx.Client", _FakeClient):
            it = self.c.metadata_provider.search_itunes("Primer")
            self.assertTrue(it["available"])
            self.assertEqual(it["results"][0]["title"], "Primer")
            self.assertEqual(it["results"][0]["release_year"], 2004)
            self.assertEqual(it["results"][0]["official_runtime_minutes"], 77)

            tvm = self.c.metadata_provider.search_tvmaze("Dark")
            self.assertTrue(tvm["available"])
            self.assertEqual(tvm["results"][0]["external_id"], "17861")

            tv_seasons = self.c.metadata_provider.fetch_tvmaze_seasons("17861")
            self.assertTrue(tv_seasons["available"])
            self.assertEqual(len(tv_seasons["seasons"]), 3)
            self.assertEqual(tv_seasons["seasons"][0]["episodes"][0]["name"], "Secrets")

            wiki = self.c.metadata_provider.search_wikipedia("Tumbbad", media_type="movie")
            self.assertTrue(wiki["available"])
            self.assertEqual(wiki["results"][0]["title"], "Tumbbad")
            self.assertEqual(wiki["results"][0]["release_year"], 2018)

            # Test fetch_candidate_details with OMDb enrichment
            from dataclasses import replace
            self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, omdb_api_key="mock_omdb")
            self.c.researcher.fetch_omdb_details = MagicMock(return_value={"data": {"external_rating": 6.9, "overview": "OMDb overview"}})
            det = self.c.metadata_provider.fetch_candidate_details(it["results"][0])
            self.assertTrue(det["available"])
            self.assertEqual(det["data"]["external_rating"], 6.9)

    def test_06_orbit_end_to_end_without_tmdb_using_itunes_and_tvmaze(self):
        from dataclasses import replace
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="", omdb_api_key="")
        self.c.researcher.search_tmdb = MagicMock(side_effect=AssertionError("TMDB should not be called when key is empty"))
        self.c.metadata_provider.search_itunes = MagicMock(return_value={
            "provider": "itunes",
            "available": True,
            "results": [{
                "provider": "itunes",
                "external_id": "99001",
                "media_type": "movie",
                "title": "Primer",
                "original_title": "Primer",
                "release_year": 2004,
                "release_date": "2004-10-08",
                "official_runtime_minutes": 77,
                "overview": "Time travel",
                "genres": ["Sci-Fi"],
                "popularity": 20.0,
                "vote_count": 1000,
            }],
        })
        self.c.metadata_provider.search_tvmaze = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "results": [{
                "provider": "tvmaze",
                "external_id": "17861",
                "media_type": "series",
                "title": "Dark",
                "original_title": "Dark",
                "release_year": 2017,
                "popularity": 40.0,
                "vote_count": 2000,
            }],
        })
        self.c.metadata_provider.fetch_tvmaze_seasons = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "data": {
                "media_type": "series",
                "title": "Dark",
                "release_year": 2017,
                "seasons": [
                    {"season_number": 1, "name": "Season 1", "air_date": "2017-12-01", "episodes": [{"episode_number": 1, "name": "Secrets", "air_date": "2017-12-01", "runtime_minutes": 52}]},
                    {"season_number": 2, "name": "Season 2", "air_date": "2019-06-21", "episodes": [{"episode_number": 1, "name": "Beginnings", "air_date": "2019-06-21", "runtime_minutes": 54}]},
                ],
            },
        })

        # 1. Movie via iTunes without TMDB
        r1 = self.c.orbit_conv.handle_add_or_followup("Add Primer", conversation_id=201)
        self.assertEqual(r1["action_taken"], "ask_movie_watched")
        self.assertIn("Primer (2004)", r1["reply"])
        r2 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=201)
        self.assertEqual(r2["action_taken"], "confirm_commit_movie")
        r3 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=201)
        self.assertEqual(r3["action_taken"], "added_watched")
        self.assertEqual(self.c.library.list_library(search="Primer")["items"][0]["status"], "watched")

        # 2. Series via TVmaze without TMDB
        s1 = self.c.orbit_conv.handle_add_or_followup("Add Dark", conversation_id=202)
        self.assertEqual(s1["action_taken"], "ask_series_entire_watched")
        self.assertIn("2 released seasons", s1["reply"])
        s2 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=202)
        self.assertEqual(s2["action_taken"], "confirm_commit_series")
        s3 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=202)
        self.assertEqual(s3["action_taken"], "series_updated")
        self.assertEqual(self.c.library.list_library(search="Dark")["items"][0]["status"], "watched")

    def test_07_misheard_voice_damer_searches_internet_and_asks_user(self):
        from dataclasses import replace
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="", omdb_api_key="")
        self.c.metadata_provider.search_itunes = MagicMock(return_value={
            "provider": "itunes",
            "available": True,
            "results": [{
                "provider": "itunes",
                "external_id": "77001",
                "media_type": "movie",
                "title": "My Friend Dahmer",
                "release_year": 2017,
                "popularity": 12.0,
            }],
        })
        self.c.metadata_provider.search_tvmaze = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "results": [{
                "provider": "tvmaze",
                "external_id": "61000",
                "media_type": "series",
                "title": "DAHMER - Monster: The Jeffrey Dahmer Story",
                "release_year": 2022,
                "popularity": 45.0,
            }],
        })
        self.c.metadata_provider.fetch_tvmaze_seasons = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "data": {
                "media_type": "series",
                "title": "DAHMER - Monster: The Jeffrey Dahmer Story",
                "release_year": 2022,
                "seasons": [
                    {"season_number": 1, "name": "Season 1", "air_date": "2022-09-21", "episodes": [{"episode_number": 1, "name": "Episode One", "air_date": "2022-09-21", "runtime_minutes": 50}]},
                ],
            },
        })

        # Voice STT misheard "Jeffrey Dahmer" as "Damer"
        r1 = self.c.orbit_conv.handle_add_or_followup("Add Damer", conversation_id=301)
        self.assertEqual(r1["action_taken"], "confirm_title_spelling")
        self.assertIn("misheard 'Damer'", r1["reply"])
        self.assertIn("DAHMER - Monster: The Jeffrey Dahmer Story", r1["reply"])
        self.assertIn("My Friend Dahmer", r1["reply"])

        # User confirms by saying the name or number ("Jeffrey Dahmer" or "1")
        r2 = self.c.orbit_conv.handle_add_or_followup("Jeffrey Dahmer", conversation_id=301)
        self.assertEqual(r2["action_taken"], "ask_series_entire_watched")
        self.assertIn("DAHMER - Monster: The Jeffrey Dahmer Story", r2["reply"])

        r3 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=301)
        self.assertEqual(r3["action_taken"], "confirm_commit_series")
        r4 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=301)
        self.assertEqual(r4["action_taken"], "series_updated")
        self.assertEqual(self.c.library.list_library(search="DAHMER")["items"][0]["status"], "watched")

    def test_08_misheard_phrase_jeffrey_damage_story_subquery_internet_search(self):
        from dataclasses import replace
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="", omdb_api_key="")

        def _itunes_side_effect(q, media_type=None):
            return {"provider": "itunes", "available": True, "results": []}

        def _tvmaze_side_effect(q):
            if "jeffrey" == q.strip().lower():
                return {
                    "provider": "tvmaze",
                    "available": True,
                    "results": [
                        {"provider": "tvmaze", "external_id": "111", "media_type": "series", "title": "Surviving Jeffrey Epstein", "release_year": 2020, "popularity": 10.0},
                        {"provider": "tvmaze", "external_id": "61000", "media_type": "series", "title": "DAHMER - Monster: The Jeffrey Dahmer Story", "release_year": 2022, "popularity": 50.0},
                    ],
                }
            return {"provider": "tvmaze", "available": True, "results": []}

        self.c.metadata_provider.search_itunes = MagicMock(side_effect=_itunes_side_effect)
        self.c.metadata_provider.search_tvmaze = MagicMock(side_effect=_tvmaze_side_effect)
        self.c.metadata_provider.fetch_tvmaze_seasons = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "data": {
                "media_type": "series",
                "title": "DAHMER - Monster: The Jeffrey Dahmer Story",
                "release_year": 2022,
                "seasons": [
                    {"season_number": 1, "name": "Season 1", "air_date": "2022-09-21", "episodes": [{"episode_number": 1, "name": "Episode One", "air_date": "2022-09-21", "runtime_minutes": 50}]},
                ],
            },
        })

        r1 = self.c.orbit_conv.handle_add_or_followup("Add the Jeffrey damage story", conversation_id=302)
        self.assertEqual(r1["action_taken"], "confirm_title_spelling")
        self.assertIn("DAHMER - Monster: The Jeffrey Dahmer Story", r1["reply"])
        r2 = self.c.orbit_conv.handle_add_or_followup("Yes", conversation_id=302)
        self.assertEqual(r2["action_taken"], "ask_series_entire_watched")

    def test_09_general_qa_cast_lookup_anti_hallucination_and_internet_recommendations(self):
        from dataclasses import replace

        # 1. Basic general question
        g = self.c.agent.handle_message("How are you?")
        self.assertEqual(g["action_taken"], "general_chat")
        self.assertIn("Boss", g["reply"])

        # 2. Seed a watched movie with cast, verify cast lookup + voice rating + internet recommendation excluding watched
        self.c.library.create_title({
            "title": "John Wick",
            "media_type": "movie",
            "release_year": 2014,
            "status": "watched",
            "genres": ["Action", "Thriller"],
            "credits": [{"name": "Keanu Reeves", "role_type": "cast"}],
        })
        c_res = self.c.agent.handle_message("Who is the main lead of John Wick?")
        self.assertEqual(c_res["action_taken"], "lookup_title_info")
        self.assertIn("Keanu Reeves", c_res["reply"])

        # 3. Anti-hallucination for unknown movie
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="", omdb_api_key="")
        self.c.metadata_provider.search_all_providers = MagicMock(return_value={"provider": "none", "available": True, "results": []})
        self.c.metadata_provider.search_wikipedia = MagicMock(return_value={"provider": "wikipedia", "available": True, "results": []})
        unk = self.c.agent.handle_message("Who is the main lead of TotallyNonExistentMovieXYZ123?")
        self.assertIn("No data found", unk["reply"])

        # 4. Voice rating update
        rt = self.c.agent.handle_message("Rate John Wick 9.5")
        self.assertEqual(rt["action_taken"], "rate_title")
        self.assertIn("9.5/10", rt["reply"])

        # 5. Internet recommendation strictly excludes watched "John Wick"
        self.c.metadata_provider.search_all_providers = MagicMock(return_value={
            "provider": "itunes",
            "available": True,
            "results": [
                {"provider": "itunes", "external_id": "1", "media_type": "movie", "title": "John Wick", "release_year": 2014},
                {"provider": "itunes", "external_id": "2", "media_type": "movie", "title": "Nobody", "release_year": 2021, "genres": ["Action"]},
            ],
        })
        rec = self.c.recommender.generate_recommendations(limit=3)
        rec_titles = [r["title"] for r in rec["recommendations"]]
        self.assertNotIn("John Wick", rec_titles)
        self.assertIn("Nobody", rec_titles)

    def test_10_continuous_context_money_heist_seasons_and_social_qa(self):
        from dataclasses import replace
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="", omdb_api_key="")
        self.c.metadata_provider.search_all_providers = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "results": [{"provider": "tvmaze", "external_id": "27436", "media_type": "series", "title": "Money Heist", "release_year": 2017, "popularity": 60.0}],
        })
        self.c.metadata_provider.fetch_candidate_details = MagicMock(return_value={
            "provider": "tvmaze",
            "available": True,
            "data": {
                "media_type": "series",
                "title": "Money Heist",
                "release_year": 2017,
                "credits": [{"name": "Álvaro Morte", "role_type": "cast"}],
                "seasons": [
                    {"season_number": i, "name": f"Season {i}", "air_date": f"20{16+i}-05-02", "episodes": [{"episode_number": 1, "name": "Ep 1", "air_date": f"20{16+i}-05-02"}]}
                    for i in range(1, 6)
                ],
            },
        })

        # 1. Social Q&A
        s1 = self.c.agent.handle_message("Are you there?")
        self.assertEqual(s1["action_taken"], "general_chat")
        self.assertNotIn("didn't quite catch", s1["reply"].lower())

        # 2. Season Q&A + contextual follow-ups without repeating "Money Heist"
        q1 = self.c.agent.handle_message("How many seasons in Money Heist?", conversation_id=501)
        self.assertEqual(q1["action_taken"], "season_lookup")
        self.assertIn("5 released seasons", q1["reply"])

        q2 = self.c.agent.handle_message("When was the last one released?", conversation_id=501)
        self.assertEqual(q2["action_taken"], "season_lookup")
        self.assertIn("Season 5", q2["reply"])
        self.assertIn("2021-05-02", q2["reply"])

        q3 = self.c.agent.handle_message("Who is the main lead of it?", conversation_id=501)
        self.assertEqual(q3["action_taken"], "lookup_title_info")
        self.assertIn("Álvaro Morte", q3["reply"])

    def test_11_imdb_suggest_series_enriches_tmdb_tvmaze_seasons_and_repair_preserves_sessions(self):
        from dataclasses import replace

        # 1. Even if candidate came from imdb_suggest (no seasons), fetch_candidate_details enriches from TMDB/TVmaze
        self.c.metadata_provider.settings = replace(self.c.metadata_provider.settings, tmdb_api_key="mock_key", omdb_api_key="")
        self.c.researcher.search_tmdb = MagicMock(return_value={
            "provider": "tmdb",
            "available": True,
            "results": [{"provider": "tmdb", "external_id": "97400", "media_type": "series", "title": "Midnight Mass", "release_year": 2021}],
        })
        self.c.researcher.fetch_tmdb_details = MagicMock(return_value={
            "provider": "tmdb",
            "available": True,
            "data": {
                "media_type": "series",
                "title": "Midnight Mass",
                "release_date": "2021-09-24",
                "release_year": 2021,
                "series_status": "Ended",
                "official_runtime_minutes": 64,
                "seasons": [{
                    "season_number": 1,
                    "name": "Limited Series",
                    "air_date": "2021-09-24",
                    "episodes": [
                        {"season_number": 1, "episode_number": i, "name": f"Book {i}", "air_date": "2021-09-24", "runtime_minutes": 64}
                        for i in range(1, 8)
                    ],
                }],
            },
        })
        det = self.c.metadata_provider.fetch_candidate_details({
            "provider": "imdb_suggest",
            "external_id": "tt10574558",
            "media_type": "series",
            "title": "Midnight Mass",
            "release_year": 2021,
        })
        self.assertTrue(det["available"])
        self.assertEqual(len(det["data"]["seasons"]), 1)
        self.assertEqual(len(det["data"]["seasons"][0]["episodes"]), 7)
        self.assertEqual(det["data"]["series_status"], "Ended")

        # 2. Repairing an existing zero-episode series preserves its watch_sessions & rating
        created = self.c.library.create_title({
            "title": "Midnight Mass",
            "media_type": "series",
            "release_year": 2021,
            "status": "watched",
        })
        tid = created["title"]["id"]
        self.c.history.record_session(title_id=tid, actual_minutes_watched=64, source="manual")
        self.c.library.set_rating_review(tid, rating=9.0, review_text="Great miniseries", private_notes="Watched")

        repaired = self.c.library.repair_title_metadata(tid, det["data"])
        self.assertEqual(len(repaired["seasons"]), 1)
        self.assertEqual(len(repaired["seasons"][0]["episodes"]), 7)
        self.assertEqual(repaired["series_status"], "Ended")
        rt = self.c.runtime_calc.calculate_title_runtime(tid)
        self.assertEqual(rt["total_episodes"], 7)
        self.assertEqual(rt["total_official_runtime_minutes"], 448)
        self.assertEqual(rt["viewing_session_count"], 1)
