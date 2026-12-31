"""RewatchManager: Enforces strict rewatch accounting for movies, series, seasons, and episodes."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.db.database import DatabaseManager


class RewatchManager:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def get_rewatch_summary(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            title_events = self.db.fetchall(
                conn,
                "SELECT * FROM viewing_events WHERE user_id = ? AND title_id = ? AND scope_type = 'title' AND status = 'completed' ORDER BY started_at ASC",
                (uid, title_id),
            )
            season_rewatches = self.db.fetchall(
                conn,
                "SELECT * FROM rewatch_records WHERE user_id = ? AND title_id = ? AND scope_type = 'season'",
                (uid, title_id),
            )
            episode_repeats = self.db.fetchall(
                conn,
                "SELECT wp.episode_id, e.season_number, e.episode_number, e.name, wp.watch_count, wp.repeat_count "
                "FROM watch_progress wp JOIN episodes e ON e.id = wp.episode_id "
                "WHERE wp.user_id = ? AND wp.title_id = ? AND wp.repeat_count > 0",
                (uid, title_id),
            )
            sessions = self.db.fetchall(
                conn,
                "SELECT actual_minutes_watched FROM watch_sessions WHERE user_id = ? AND title_id = ?",
                (uid, title_id),
            )

        completed_count = len(title_events)
        return {
            "title_id": title_id,
            "first_watched_date": title_events[0]["completed_at"] if title_events else None,
            "most_recent_watched_date": title_events[-1]["completed_at"] if title_events else None,
            "total_completed_viewings": completed_count,
            "title_rewatch_count": max(0, completed_count - 1),
            "season_rewatch_count": len(season_rewatches),
            "episode_repeat_records": episode_repeats,
            "total_sessions": len(sessions),
            "actual_viewing_minutes": sum(int(s.get("actual_minutes_watched") or 0) for s in sessions),
        }

    def check_rewatch_intent(self, conn: Any, uid: int, title_id: int, confirm_rewatch: bool, is_historical_import: bool) -> dict[str, Any]:
        """Determine whether a new viewing requires explicit rewatch confirmation."""
        if is_historical_import:
            return {"needs_confirmation": False, "is_rewatch": False}
        active_event = self.db.fetchone(
            conn,
            "SELECT * FROM viewing_events WHERE user_id = ? AND title_id = ? AND scope_type = 'title' AND status = 'in_progress' ORDER BY id DESC LIMIT 1",
            (uid, title_id),
        )
        if active_event:
            return {"needs_confirmation": False, "is_rewatch": bool(active_event["is_rewatch"]), "active_event": active_event}

        completed_events = self.db.fetchall(
            conn,
            "SELECT id FROM viewing_events WHERE user_id = ? AND title_id = ? AND scope_type = 'title' AND status = 'completed'",
            (uid, title_id),
        )
        if completed_events and not confirm_rewatch:
            return {
                "needs_confirmation": True,
                "existing_completed_count": len(completed_events),
                "message": "This title is already marked watched. Please confirm if you want to record a new rewatch event.",
            }
        return {
            "needs_confirmation": False,
            "is_rewatch": len(completed_events) > 0,
            "next_event_number": len(completed_events) + 1,
            "next_rewatch_number": len(completed_events),
        }

    def finalize_event_rewatch_if_applicable(
        self, conn: Any, uid: int, title_id: int, viewing_event_id: int, scope_type: str = "title",
        season_id: int | None = None, episode_id: int | None = None, completed_at: str | None = None, notes: str | None = None
    ) -> dict[str, Any] | None:
        """Increment rewatch_records exactly once when a subsequent viewing event completes."""
        existing_record = self.db.fetchone(
            conn, "SELECT id FROM rewatch_records WHERE viewing_event_id = ?", (viewing_event_id,)
        )
        if existing_record:
            return existing_record

        event = self.db.fetchone(conn, "SELECT * FROM viewing_events WHERE id = ?", (viewing_event_id,))
        if not event or event["status"] != "completed" or not event["is_rewatch"]:
            return None

        ts = completed_at or datetime.now(timezone.utc).isoformat()
        rewatch_id = self.db.insert_returning_id(
            conn,
            """
            INSERT INTO rewatch_records (user_id, title_id, scope_type, season_id, episode_id, viewing_event_id, rewatch_number, completed_at, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, title_id, scope_type, season_id, episode_id, viewing_event_id, event["rewatch_number"], ts, notes),
        )
        return self.db.fetchone(conn, "SELECT * FROM rewatch_records WHERE id = ?", (rewatch_id,))

    def most_rewatched(self, limit: int = 10, user_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            rows = self.db.fetchall(
                conn,
                """
                SELECT t.id AS title_id, t.title, t.media_type, t.release_year, t.poster_url,
                       COUNT(r.id) AS rewatch_count,
                       MAX(r.completed_at) AS last_rewatched_at
                FROM rewatch_records r
                JOIN titles t ON t.id = r.title_id
                WHERE r.user_id = ? AND r.scope_type = 'title'
                GROUP BY t.id
                ORDER BY rewatch_count DESC, last_rewatched_at DESC
                LIMIT ?
                """,
                (uid, limit),
            )
        return rows
