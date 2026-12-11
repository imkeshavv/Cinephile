"""WatchStatusService: Unified movie/series viewing-status updates (Watched, Watchlist, Pending, Rewatch)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from app.db.database import DatabaseManager
from app.services.history_manager import HistoryManager
from app.services.library_manager import LibraryManager


class WatchStatusService:
    """Single source of truth for adding/updating titles based on Boss's actual viewing status."""

    def __init__(self, db: DatabaseManager, library: LibraryManager, history: HistoryManager):
        self.db = db
        self.library = library
        self.history = history

    @staticmethod
    def _is_episode_released(air_date_str: str | None) -> bool:
        if not air_date_str:
            return True  # If episode air_date is omitted on an already-released season, allow tracking
        try:
            parts = air_date_str.strip()[:10].split("-")
            if len(parts) == 3:
                return date(int(parts[0]), int(parts[1]), int(parts[2])) <= date.today()
        except Exception:
            return True
        return True

    def add_movie_with_status(
        self,
        metadata: dict[str, Any],
        watched: bool,
        rewatch: bool = False,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Add a movie to Watched (never Watchlist) or Watchlist (never Watched), or log a Rewatch."""
        existing = self.library.find_duplicate(
            metadata["title"],
            "movie",
            metadata.get("release_year"),
            metadata.get("external_ids"),
        )
        if existing:
            tid = int(existing["id"])
            if rewatch:
                sess = self.history.record_session(title_id=tid, confirm_rewatch=True, source="orbit", user_id=user_id)
                return {
                    "status": "rewatch_logged",
                    "created": False,
                    "session": sess,
                    "title": self.library.get_title_detail(tid, user_id=user_id),
                }
            if watched and existing.get("status") != "watched":
                self.library.update_title(
                    tid,
                    {"status": "watched", "in_watchlist": False, "in_pending": False, "mark_manual_override": False},
                    user_id=user_id,
                )
                self.history.record_session(title_id=tid, source="orbit", user_id=user_id)
                return {"status": "marked_watched", "created": False, "title": self.library.get_title_detail(tid, user_id=user_id)}
            if not watched:
                self.library.update_title(
                    tid,
                    {"status": "watchlist", "in_watchlist": True, "in_pending": False, "mark_manual_override": False},
                    user_id=user_id,
                )
                return {"status": "already_in_library", "created": False, "title": self.library.get_title_detail(tid, user_id=user_id)}
            return {"status": "already_in_library", "created": False, "title": self.library.get_title_detail(tid, user_id=user_id)}

        target_status = "watched" if watched else "watchlist"
        payload = {
            **metadata,
            "media_type": "movie",
            "status": target_status,
            "in_watchlist": not watched,
            "in_pending": False,
        }
        res = self.library.create_title(payload, user_id=user_id)
        tid = int(res["title"]["id"])
        if watched:
            self.history.record_session(title_id=tid, source="orbit", user_id=user_id)
        return {
            "status": "added_watched" if watched else "added_watchlist",
            "created": res["created"],
            "title": self.library.get_title_detail(tid, user_id=user_id),
        }

    def apply_series_season_plan(
        self,
        metadata: dict[str, Any],
        watched_seasons: list[int],
        pending_seasons: list[int],
        watching_seasons: list[int] | None = None,
        upcoming_seasons: list[int] | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Create/update a series and apply season-level Watched / Pending / Watching / Upcoming statuses."""
        watching_seasons = watching_seasons or []
        upcoming_seasons = upcoming_seasons or []

        # Determine overall library status from season plan
        if watched_seasons and not pending_seasons and not watching_seasons:
            overall_status = "watched"
            in_wl = False
            in_pend = False
        elif watched_seasons or watching_seasons:
            overall_status = "watching"
            in_wl = False
            in_pend = bool(pending_seasons)
        else:
            overall_status = "pending"
            in_wl = False
            in_pend = True

        payload = {
            **metadata,
            "media_type": metadata.get("media_type") or "series",
            "status": overall_status,
            "in_watchlist": in_wl,
            "in_pending": in_pend,
        }
        res = self.library.create_title(payload, user_id=user_id)
        tid = int(res["title"]["id"])
        now_ts = datetime.now(timezone.utc).isoformat()
        watched_ep_ids: list[int] = []

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)

            for snum in watched_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'watched' WHERE title_id = ? AND season_number = ?",
                    (tid, snum),
                )
                eps = self.db.fetchall(
                    conn,
                    "SELECT id, air_date FROM episodes WHERE title_id = ? AND season_number = ?",
                    (tid, snum),
                )
                for ep in eps:
                    if not self._is_episode_released(ep.get("air_date")):
                        continue
                    watched_ep_ids.append(int(ep["id"]))
                    self.db.execute(
                        conn,
                        """
                        INSERT INTO watch_progress (user_id, title_id, episode_id, watched, watch_count, repeat_count, last_watched_at)
                        VALUES (?, ?, ?, 1, 1, 0, ?)
                        ON CONFLICT(user_id, title_id, episode_id) DO UPDATE SET
                            watched = 1,
                            watch_count = MAX(1, watch_progress.watch_count),
                            last_watched_at = excluded.last_watched_at,
                            updated_at = datetime('now')
                        """,
                        (uid, tid, ep["id"], now_ts),
                    )

            for snum in watching_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'watching' WHERE title_id = ? AND season_number = ?",
                    (tid, snum),
                )

            for snum in pending_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'pending' WHERE title_id = ? AND season_number = ?",
                    (tid, snum),
                )

            for snum in upcoming_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'upcoming' WHERE title_id = ? AND season_number = ?",
                    (tid, snum),
                )

            self.db.execute(
                conn,
                """
                UPDATE library_items
                SET status = ?, in_watchlist = ?, in_pending = ?, updated_at = datetime('now')
                WHERE user_id = ? AND title_id = ?
                """,
                (overall_status, 1 if in_wl else 0, 1 if in_pend else 0, uid, tid),
            )

        if watched_ep_ids:
            self.history.record_session(
                title_id=tid,
                episode_ids=watched_ep_ids,
                is_partial=bool(pending_seasons or watching_seasons),
                complete_event=not bool(pending_seasons or watching_seasons),
                source="orbit",
                user_id=user_id,
            )

        return {
            "status": "series_updated",
            "created": res["created"],
            "watched_seasons": watched_seasons,
            "pending_seasons": pending_seasons,
            "watching_seasons": watching_seasons,
            "upcoming_seasons": upcoming_seasons,
            "title": self.library.get_title_detail(tid, user_id=user_id),
        }
