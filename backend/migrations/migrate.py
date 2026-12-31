"""Idempotent migration runner for Cinephile OS (SQLite & PostgreSQL)."""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent


def _translate_sqlite_to_postgres(sql: str) -> str:
    """Convert SQLite DDL constructs to PostgreSQL equivalents."""
    pg_sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    pg_sql = pg_sql.replace("DEFAULT (datetime('now'))", "DEFAULT CURRENT_TIMESTAMP")
    pg_sql = re.sub(r"\bREAL\b", "DOUBLE PRECISION", pg_sql)
    pg_sql = re.sub(
        r"(?i)\bALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS\b)",
        r"ALTER TABLE \1 ADD COLUMN IF NOT EXISTS ",
        pg_sql,
    )
    return pg_sql


def _exec_sqlite_migration(conn: sqlite3.Connection, sql_text: str) -> None:
    """Execute a migration script on SQLite, skipping ADD COLUMN if the column already exists."""
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]
    add_col_re = re.compile(
        r"^(?:--[^\n]*\n\s*)*ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)\b",
        re.IGNORECASE,
    )
    for stmt in statements:
        m = add_col_re.match(stmt)
        if m:
            table_name, col_name = m.group(1), m.group(2)
            existing_cols = {
                row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            if col_name in existing_cols:
                continue
        conn.execute(stmt)


def run_migrations(database_url: str | None = None) -> list[str]:
    """Apply all pending .sql migrations in lexical order."""
    db_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./cinephile_os.db")
    applied: list[str] = []

    if db_url.startswith("sqlite"):
        db_path = db_url.replace("sqlite:///", "")
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
            )
            existing = {
                row[0]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                version = sql_file.name
                if version in existing:
                    continue
                _exec_sqlite_migration(conn, sql_file.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
                conn.commit()
                applied.append(version)
        finally:
            conn.close()
    elif db_url.startswith("postgresql") or db_url.startswith("postgres"):
        try:
            import psycopg2  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL DATABASE_URL configured, but psycopg2 is not installed. "
                "Install psycopg2-binary from requirements.txt."
            ) from exc
        conn = psycopg2.connect(db_url)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    "version TEXT PRIMARY KEY, applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
                )
                cur.execute("SELECT version FROM schema_migrations")
                existing = {row[0] for row in cur.fetchall()}
                for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                    version = sql_file.name
                    if version in existing:
                        continue
                    pg_sql = _translate_sqlite_to_postgres(sql_file.read_text(encoding="utf-8"))
                    cur.execute(pg_sql)
                    cur.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
                    applied.append(version)
            conn.commit()
        finally:
            conn.close()
    else:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {db_url}")

    return applied


if __name__ == "__main__":
    applied_versions = run_migrations()
    print(f"Applied migrations: {applied_versions or 'none (up to date)'}")
