"""WatchlistService: Default watchlist addition, season-level watchlist/pending, and duplicate checks."""
from __future__ import annotations

from typing import Any

from app.db.database import DatabaseManager
from app.services.history_manager import HistoryManager
from app.services.library_manager import LibraryManager
from app.services.metadata_reconciler import MetadataReconciler


class WatchlistService:
    """Manages watchlist, pending, watched, and season-level watchlist/pending state."""

    def __init__(
        self,
        db: DatabaseManager,
        library: LibraryManager,
        history: HistoryManager,
        reconciler: MetadataReconciler,
    ):
        self.db = db
        self.library = library
        self.history = history
        self.reconciler = reconciler

    def find_existing(
        self,
        title: str,
        media_type: str | None = None,
        release_year: int | None = None,
        external_ids: dict[str, str] | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any] | None:
        if media_type:
            found = self.library.find_duplicate(title, media_type, release_year, external_ids)
            return self.library.get_title_detail(found["id"], user_id=user_id) if found else None
        for mt in ("movie", "series", "anime"):
            found = self.library.find_duplicate(title, mt, release_year, external_ids)
            if found:
                return self.library.get_title_detail(found["id"], user_id=user_id)
        return None

    def add_movie_to_watchlist(
        self,
        metadata: dict[str, Any],
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Add a movie to the movie watchlist by default (never marks it watched)."""
        payload = {
            **metadata,
            "media_type": "movie",
            "status": "watchlist",
            "in_watchlist": True,
            "in_pending": False,
        }
        res = self.library.create_title(payload, user_id=user_id)
        title_id = res["title"]["id"]
        if not res["created"]:
            # Ensure existing non-watched title is placed in watchlist without duplicating
            if res["title"]["status"] != "watched":
                self.library.update_title(
                    title_id,
                    {"status": "watchlist", "in_watchlist": True, "in_pending": False, "mark_manual_override": False},
                    user_id=user_id,
                )
        return {
            "status": "added_to_watchlist" if res["created"] else "already_in_library",
            "created": res["created"],
            "title": self.library.get_title_detail(title_id, user_id=user_id),
        }

    def add_series_with_seasons(
        self,
        metadata: dict[str, Any],
        watchlist_seasons: list[int],
        pending_seasons: list[int],
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Add a series to watchlist and assign season-level watchlist vs pending statuses."""
        payload = {
            **metadata,
            "media_type": metadata.get("media_type") or "series",
            "status": "watchlist",
            "in_watchlist": True,
            "in_pending": bool(pending_seasons and not watchlist_seasons),
        }
        res = self.library.create_title(payload, user_id=user_id)
        title_id = res["title"]["id"]

        with self.db.transaction() as conn:
            for snum in watchlist_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'watchlist' WHERE title_id = ? AND season_number = ?",
                    (title_id, snum),
                )
            for snum in pending_seasons:
                self.db.execute(
                    conn,
                    "UPDATE seasons SET watch_status = 'pending' WHERE title_id = ? AND season_number = ?",
                    (title_id, snum),
                )
            # Mark any remaining unreleased/future seasons as pending
            self.db.execute(
                conn,
                "UPDATE seasons SET watch_status = 'pending' WHERE title_id = ? AND watch_status = 'plan_to_watch' AND season_number > 0",
                (title_id,),
            )

        return {
            "status": "added_to_watchlist" if res["created"] else "updated_seasons",
            "created": res["created"],
            "watchlist_seasons": watchlist_seasons,
            "pending_seasons": pending_seasons,
            "title": self.library.get_title_detail(title_id, user_id=user_id),
        }

    def move_to_pending(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        return self.library.update_title(
            title_id,
            {"status": "pending", "in_watchlist": False, "in_pending": True, "mark_manual_override": False},
            user_id=user_id,
        )

    def mark_as_watched(
        self,
        title_id: int,
        confirm_rewatch: bool = False,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        return self.history.record_session(
            title_id=title_id,
            confirm_rewatch=confirm_rewatch,
            source="orbit_voice",
            user_id=user_id,
        )
