"""Transactional database manager supporting SQLite (dev/desktop) and PostgreSQL."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from migrations.migrate import run_migrations
from app.db.orm import create_session_factory


class DatabaseManager:
    """Thin, safe relational DB adapter with explicit transaction boundaries."""

    def __init__(self, database_url: str):
        self.database_url = database_url
        self.is_sqlite = database_url.startswith("sqlite")
        if self.is_sqlite:
            self.sqlite_path = database_url.replace("sqlite:///", "")
            if self.sqlite_path != ":memory:":
                Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        else:
            self.sqlite_path = ""
        self.engine, self.SessionLocal = create_session_factory(database_url)

    def init_db(self) -> list[str]:
        """Run migrations and ensure default local user profile exists."""
        applied = run_migrations(self.database_url)
        with self.transaction() as conn:
            if self.is_sqlite:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                for col, ddl in (
                    ("subscription_status", "ALTER TABLE users ADD COLUMN subscription_status TEXT DEFAULT 'inactive'"),
                    ("subscription_plan", "ALTER TABLE users ADD COLUMN subscription_plan TEXT"),
                    ("subscription_expires_at", "ALTER TABLE users ADD COLUMN subscription_expires_at TEXT"),
                    ("subscription_cancelled_at", "ALTER TABLE users ADD COLUMN subscription_cancelled_at TEXT"),
                    ("is_email_verified", "ALTER TABLE users ADD COLUMN is_email_verified INTEGER NOT NULL DEFAULT 1"),
                    ("email_verified_at", "ALTER TABLE users ADD COLUMN email_verified_at TEXT"),
                ):
                    if col not in cols:
                        conn.execute(ddl)
            row = self.fetchone(conn, "SELECT id FROM users WHERE username = ?", ("cinephile",))
            if not row:
                self.execute(
                    conn,
                    "INSERT INTO users (username, display_name, email, role, region) VALUES (?, ?, ?, 'user', ?)",
                    ("cinephile", "Cinephile", "local@cinephile.os", "IN"),
                )
                user = self.fetchone(conn, "SELECT id FROM users WHERE username = ?", ("cinephile",))
                if user:
                    self.execute(
                        conn,
                        "INSERT OR IGNORE INTO export_preferences (user_id) VALUES (?)",
                        (user["id"],),
                    )
        return applied

    def _connect(self):
        if self.is_sqlite:
            conn = sqlite3.connect(self.sqlite_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            return conn
        import psycopg2  # type: ignore
        import psycopg2.extras  # type: ignore

        return psycopg2.connect(self.database_url, cursor_factory=psycopg2.extras.RealDictCursor)

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _adapt_sql(self, sql: str) -> str:
        if self.is_sqlite:
            return sql
        adapted = sql.replace("?", "%s").replace("datetime('now')", "CURRENT_TIMESTAMP")
        if "INSERT OR IGNORE" in adapted:
            adapted = adapted.replace("INSERT OR IGNORE", "INSERT")
            if "ON CONFLICT" not in adapted.upper():
                adapted = adapted.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        return adapted

    def execute(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
        adapted = self._adapt_sql(sql)
        cur = conn.cursor()
        cur.execute(adapted, params)
        return cur

    def insert_returning_id(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> int:
        if self.is_sqlite:
            cur = self.execute(conn, sql, params)
            return int(cur.lastrowid)
        sql_with_ret = sql.rstrip().rstrip(";")
        if "RETURNING " not in sql_with_ret.upper():
            sql_with_ret = f"{sql_with_ret} RETURNING id"
        row = self.fetchone(conn, sql_with_ret, params)
        if not row:
            raise RuntimeError("INSERT did not return an id.")
        return int(row["id"])

    def fetchone(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        cur = self.execute(conn, sql, params)
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = self.execute(conn, sql, params)
        return [dict(r) for r in cur.fetchall()]

    def get_default_user_id(self, conn: Any) -> int:
        row = self.fetchone(conn, "SELECT id FROM users ORDER BY id ASC LIMIT 1")
        if not row:
            return self.insert_returning_id(
                conn,
                "INSERT INTO users (username, display_name, region) VALUES (?, ?, ?)",
                ("cinephile", "Cinephile", "IN"),
            )
        return int(row["id"])


def json_loads_safe(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default
