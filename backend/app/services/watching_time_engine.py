"""Centralized WatchingTimeEngine: seconds-precision viewing time calculations."""
from __future__ import annotations

from typing import Any

from app.db.database import DatabaseManager


class WatchingTimeEngine:
    """Computes first-watch, rewatch, and total viewing time in seconds from actual viewing sessions."""

    def __init__(self, db: DatabaseManager):
        self.db = db

    @staticmethod
    def _session_seconds(row: dict[str, Any]) -> int:
        sec = int(row.get("actual_seconds_watched") or 0)
        if sec > 0:
            return sec
        return int(row.get("actual_minutes_watched") or 0) * 60

    def get_summary(self, year: int | None = None, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            sql = """
                SELECT ws.id, ws.title_id, ws.actual_minutes_watched, ws.actual_seconds_watched,
                       ws.watched_at, t.media_type, COALESCE(ve.is_rewatch, 0) AS is_rewatch
                FROM watch_sessions ws
                JOIN titles t ON t.id = ws.title_id
                LEFT JOIN viewing_events ve ON ve.id = ws.viewing_event_id
                WHERE ws.user_id = ?
            """
            params: list[Any] = [uid]
            if year:
                sql += " AND substr(ws.watched_at, 1, 4) = ?"
                params.append(str(year))

            rows = self.db.fetchall(conn, sql, tuple(params))

        movie_first = 0
        movie_rewatch = 0
        series_first = 0
        series_rewatch = 0

        for r in rows:
            secs = self._session_seconds(r)
            is_rw = bool(r.get("is_rewatch"))
            if r.get("media_type") == "movie":
                if is_rw:
                    movie_rewatch += secs
                else:
                    movie_first += secs
            else:
                # Web series, TV shows, and anime
                if is_rw:
                    series_rewatch += secs
                else:
                    series_first += secs

        movie_total = movie_first + movie_rewatch
        series_total = series_first + series_rewatch
        overall_total = movie_total + series_total

        return {
            "year": year,
            "movies": {
                "first_watch_seconds": movie_first,
                "rewatch_seconds": movie_rewatch,
                "total_seconds": movie_total,
            },
            "series_and_tv": {
                "first_watch_seconds": series_first,
                "rewatch_seconds": series_rewatch,
                "total_seconds": series_total,
            },
            "overall": {
                "movie_total_seconds": movie_total,
                "series_tv_total_seconds": series_total,
                "overall_entertainment_seconds": overall_total,
            },
        }

    def get_title_time(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            title = self.db.fetchone(conn, "SELECT id, media_type, official_runtime_minutes, official_runtime_seconds FROM titles WHERE id = ?", (title_id,))
            if not title:
                raise ValueError(f"Title {title_id} not found")
            rows = self.db.fetchall(
                conn,
                """
                SELECT ws.actual_minutes_watched, ws.actual_seconds_watched, COALESCE(ve.is_rewatch, 0) AS is_rewatch
                FROM watch_sessions ws
                LEFT JOIN viewing_events ve ON ve.id = ws.viewing_event_id
                WHERE ws.user_id = ? AND ws.title_id = ?
                """,
                (uid, title_id),
            )

        first_sec = 0
        rewatch_sec = 0
        for r in rows:
            secs = self._session_seconds(r)
            if r.get("is_rewatch"):
                rewatch_sec += secs
            else:
                first_sec += secs
        ref_sec = int(title.get("official_runtime_seconds") or 0) or (int(title.get("official_runtime_minutes") or 0) * 60)
        return {
            "title_id": title_id,
            "official_runtime_seconds": ref_sec,
            "first_watch_seconds": first_sec,
            "rewatch_seconds": rewatch_sec,
            "total_seconds": first_sec + rewatch_sec,
            "session_count": len(rows),
        }
