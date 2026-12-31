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
            with self.assertRaises(ValueError):
                with db.transaction():
                    raise ValueError("boom")
            mock_conn.rollback.assert_called_once()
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
