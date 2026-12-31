"""Tests for LibraryManager and ImportOrchestrator title/external_ids ID retrieval on SQLite & PostgreSQL."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.config import Settings
from app.main import create_app


class LibraryPostgresReturningIdTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        settings = Settings(
            environment="test",
            auth_required=False,
            jwt_secret="test-library-pg-secret-0123456789",
            database_url=f"sqlite:///{(tmp_path / 'lib_pg_test.db').as_posix()}",
            exports_dir=tmp_path / "exports",
            backups_dir=tmp_path / "backups",
        )
        self.app = create_app(settings)
        self.c = self.app.state.container

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_title_and_one_command_import_bind_real_title_id_in_external_ids(self):
        res = self.c.library.create_title(
            {
                "media_type": "series",
                "title": "Severance",
                "release_year": 2022,
                "external_ids": {"tmdb": "95396", "imdb": "tt11280740"},
                "genres": ["Sci-Fi", "Thriller"],
                "credits": [{"name": "Dan Erickson", "role_type": "creator"}],
                "seasons": [
                    {
                        "season_number": 1,
                        "name": "Season 1",
                        "episodes": [{"episode_number": 1, "name": "Good News About Hell", "runtime_minutes": 57}],
                    }
                ],
                "status": "watchlist",
            }
        )
        self.assertTrue(res["created"])
        tid = res["title"]["id"]
        self.assertGreater(tid, 0)

        with self.c.db.transaction() as conn:
            ext_rows = self.c.db.fetchall(conn, "SELECT title_id, provider, external_id FROM external_ids WHERE provider = 'tmdb' AND external_id = '95396'")
            self.assertEqual(len(ext_rows), 1)
            self.assertEqual(ext_rows[0]["title_id"], tid)

            season_rows = self.c.db.fetchall(conn, "SELECT id, title_id FROM seasons WHERE title_id = ?", (tid,))
            self.assertEqual(len(season_rows), 1)
            ep_rows = self.c.db.fetchall(conn, "SELECT title_id, season_id FROM episodes WHERE title_id = ?", (tid,))
            self.assertEqual(len(ep_rows), 1)
            self.assertEqual(ep_rows[0]["season_id"], season_rows[0]["id"])

        # Test one_command_import path with mocked TMDB/OMDb
        with patch.object(
            self.c.researcher,
            "search_tmdb",
            return_value={
                "available": True,
                "results": [{"external_id": "27205", "media_type": "movie", "title": "Inception", "release_year": 2010}],
            },
        ), patch.object(
            self.c.researcher,
            "fetch_tmdb_details",
            return_value={
                "confidence": 0.95,
                "data": {
                    "media_type": "movie",
                    "title": "Inception",
                    "release_year": 2010,
                    "external_ids": {"tmdb": "27205", "imdb": "tt1375666"},
                    "genres": ["Sci-Fi"],
                },
            },
        ), patch.object(self.c.researcher, "fetch_omdb_details", return_value={"data": None}):
            imp = self.c.importer.one_command_import("Inception", media_type="movie")

        self.assertEqual(imp["status"], "imported")
        imp_tid = imp["title"]["id"]
        self.assertGreater(imp_tid, 0)
        with self.c.db.transaction() as conn:
            ext_imp = self.c.db.fetchall(conn, "SELECT title_id FROM external_ids WHERE provider = 'tmdb' AND external_id = '27205'")
            self.assertEqual(len(ext_imp), 1)
            self.assertEqual(ext_imp[0]["title_id"], imp_tid)

    def test_insert_returning_id_postgresql_path_uses_returning_id_and_never_zero(self):
        db = self.c.db
        mock_conn = MagicMock()
        executed_sql: list[str] = []

        def fake_fetchone(conn, sql, params=()):
            executed_sql.append(db._adapt_sql(sql))
            return {"id": 42}

        orig_is_sqlite = db.is_sqlite
        try:
            db.is_sqlite = False
            with patch.object(db, "fetchone", side_effect=fake_fetchone):
                new_id = db.insert_returning_id(
                    mock_conn,
                    "INSERT INTO titles (media_type, title, slug) VALUES (?, ?, ?)",
                    ("movie", "Interstellar", "interstellar-2014"),
                )
        finally:
            db.is_sqlite = orig_is_sqlite

        self.assertEqual(new_id, 42)
        self.assertEqual(len(executed_sql), 1)
        self.assertIn("RETURNING id", executed_sql[0])
        self.assertIn("%s", executed_sql[0])

    def test_pg_pool_return_rollback_recovery_exhaustion_and_close(self):
        db = self.c.db
        mock_conn = MagicMock()
        mock_conn.closed = 0
        mock_pool = MagicMock()
        mock_pool.getconn.return_value = mock_conn

        orig_is_sqlite = db.is_sqlite
        orig_pool = db._pg_pool
        try:
            db.is_sqlite = False
            db._pg_pool = mock_pool

            # 1. Normal transaction commits and returns connection without closing
            with db.transaction() as conn:
                self.assertIs(conn, mock_conn)
            mock_conn.commit.assert_called_once()
            mock_pool.putconn.assert_called_with(mock_conn, close=False)

            # 2. Exception triggers rollback and returns connection with close=True
            mock_pool.putconn.reset_mock()
            mock_conn.rollback.reset_mock()
            with self.assertRaises(ValueError):
                with db.transaction():
                    raise ValueError("boom")
            self.assertGreaterEqual(mock_conn.rollback.call_count, 1)
            mock_pool.putconn.assert_called_with(mock_conn, close=True)

            # 3. Closed connection from pool is discarded and replaced
            closed_conn = MagicMock()
            closed_conn.closed = 1
            fresh_conn = MagicMock()
            fresh_conn.closed = 0
            mock_pool.getconn.side_effect = [closed_conn, fresh_conn]
            mock_pool.putconn.reset_mock()
            got = db._connect()
            self.assertIs(got, fresh_conn)
            mock_pool.putconn.assert_called_with(closed_conn, close=True)

            # 4. Transient pool exhaustion retries and succeeds
            mock_pool.getconn.side_effect = [RuntimeError("connection pool exhausted"), fresh_conn]
            got2 = db._connect()
            self.assertIs(got2, fresh_conn)

            # 5. Shutdown closes pool
            db.close_pool()
            mock_pool.closeall.assert_called_once()
            self.assertIsNone(db._pg_pool)
        finally:
            db.is_sqlite = orig_is_sqlite
            db._pg_pool = orig_pool

    def test_concurrent_reads_and_008_indexes_present(self):
        import concurrent.futures

        with self.c.db.transaction() as conn:
            idxs = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
            }
        for expected in (
            "idx_library_user_updated",
            "idx_library_user_added",
            "idx_watch_progress_user_watched",
            "idx_ratings_user_title",
            "idx_title_credits_title_role",
        ):
            self.assertIn(expected, idxs)

        self.c.library.create_title({"media_type": "movie", "title": "Concurrent Movie", "release_year": 2020})

        def read_once(_):
            return self.c.library.list_library(page_size=10)["total"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(read_once, range(12)))
        self.assertEqual(results, [1] * 12)

    def test_record_watch_sessions_viewing_event_fk_and_rollback(self):
        from fastapi.testclient import TestClient

        client = TestClient(self.app)
        created = self.c.library.create_title(
            {
                "media_type": "movie",
                "title": "Dune",
                "release_year": 2021,
                "official_runtime_minutes": 155,
            }
        )
        tid = created["title"]["id"]

        # 1. Record two watch sessions via POST /api/history/sessions
        r1 = client.post(
            "/api/history/sessions",
            json={"title_id": tid, "watched_at": "2026-01-01T20:00:00Z", "actual_minutes_watched": 155},
        )
        self.assertEqual(r1.status_code, 200)
        s1 = r1.json()["session"]
        self.assertGreater(s1["id"], 0)
        self.assertGreater(s1["viewing_event_id"], 0)

        r2 = client.post(
            "/api/history/sessions",
            json={"title_id": tid, "watched_at": "2026-02-01T20:00:00Z", "actual_minutes_watched": 155, "confirm_rewatch": True},
        )
        self.assertEqual(r2.status_code, 200)
        s2 = r2.json()["session"]
        self.assertGreater(s2["id"], s1["id"])
        self.assertGreater(s2["viewing_event_id"], s1["viewing_event_id"])

        with self.c.db.transaction() as conn:
            events = self.c.db.fetchall(conn, "SELECT id FROM viewing_events WHERE title_id = ? ORDER BY id ASC", (tid,))
            self.assertEqual([e["id"] for e in events], [s1["viewing_event_id"], s2["viewing_event_id"]])

        # 2. Rollback when watch_sessions insert fails after viewing_events insert
        with self.c.db.transaction() as conn:
            before_events = len(self.c.db.fetchall(conn, "SELECT id FROM viewing_events WHERE title_id = ?", (tid,)))

        orig_insert = self.c.db.insert_returning_id

        def fail_on_watch_sessions(conn, sql, params=()):
            if "INSERT INTO watch_sessions" in sql:
                raise RuntimeError("simulated watch_sessions failure")
            return orig_insert(conn, sql, params)

        with patch.object(self.c.db, "insert_returning_id", side_effect=fail_on_watch_sessions):
            with self.assertRaises(RuntimeError):
                self.c.history.record_session(tid, watched_at="2026-03-01T20:00:00Z", actual_minutes_watched=60, confirm_rewatch=True)

        with self.c.db.transaction() as conn:
            after_events = len(self.c.db.fetchall(conn, "SELECT id FROM viewing_events WHERE title_id = ?", (tid,)))
        self.assertEqual(after_events, before_events)

    def test_record_session_postgresql_returning_id_uses_event_id_not_zero(self):
        orig_is_sqlite = self.c.db.is_sqlite
        created = self.c.library.create_title({"media_type": "movie", "title": "Arrival", "release_year": 2016, "official_runtime_minutes": 116})
        tid = created["title"]["id"]

        captured_inserts: list[tuple[str, tuple]] = []

        def fake_insert_returning_id(conn, sql, params=()):
            captured_inserts.append((sql, params))
            if "INSERT INTO viewing_events" in sql:
                return 777
            if "INSERT INTO watch_sessions" in sql:
                return 888
            return 999

        with self.c.db.transaction() as conn:
            title_row = self.c.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (tid,))

        orig_pool = self.c.db._pg_pool
        mock_conn = MagicMock()
        mock_conn.closed = 0
        mock_pool = MagicMock()
        mock_pool.getconn.return_value = mock_conn
        try:
            self.c.db.is_sqlite = False
            self.c.db._pg_pool = mock_pool
            with patch.object(self.c.db, "insert_returning_id", side_effect=fake_insert_returning_id), \
                 patch.object(self.c.db, "fetchone", side_effect=[
                     title_row,  # title lookup
                     None,       # dedupe check
                     None,       # active_event
                     {"cnt": 0}, # prior_completed
                     {"id": 888, "viewing_event_id": 777, "episodes_watched_count": 0},  # final session fetch
                     {"id": 777, "status": "completed"},  # final event fetch
                 ]), \
                 patch.object(self.c.db, "execute", return_value=MagicMock()), \
                 patch.object(self.c.rewatch, "finalize_event_rewatch_if_applicable", return_value=None):
                res = self.c.history.record_session(tid, watched_at="2026-04-01T20:00:00Z", actual_minutes_watched=116, user_id=1)
        finally:
            self.c.db.is_sqlite = orig_is_sqlite
            self.c.db._pg_pool = orig_pool

        self.assertEqual(res["session"]["viewing_event_id"], 777)
        ws_inserts = [p for sql, p in captured_inserts if "INSERT INTO watch_sessions" in sql]
        self.assertEqual(len(ws_inserts), 1)
        self.assertEqual(ws_inserts[0][2], 777)

    def test_pg_pool_recovers_from_stale_idle_connection_via_select_1(self):
        db = self.c.db
        stale_conn = MagicMock()
        stale_conn.closed = 0
        stale_cursor = MagicMock()
        stale_cursor.execute.side_effect = RuntimeError("SSL SYSCALL error: EOF detected")
        stale_conn.cursor.return_value.__enter__.return_value = stale_cursor

        fresh_conn = MagicMock()
        fresh_conn.closed = 0
        mock_pool = MagicMock()
        mock_pool.getconn.side_effect = [stale_conn, fresh_conn]

        orig_is_sqlite = db.is_sqlite
        orig_pool = db._pg_pool
        try:
            db.is_sqlite = False
            db._pg_pool = mock_pool
            got = db._connect()
            self.assertIs(got, fresh_conn)
            mock_pool.putconn.assert_called_with(stale_conn, close=True)
        finally:
            db.is_sqlite = orig_is_sqlite
            db._pg_pool = orig_pool
