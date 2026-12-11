"""EpisodeTrackingService: Episode-level progress, season completion %, and non-destructive season refresh."""
from __future__ import annotations

from typing import Any

from app.db.database import DatabaseManager
from app.services.history_manager import HistoryManager


class EpisodeTrackingService:
    """Manages individual episode tracking, completion %, and safe new-season detection."""

    def __init__(self, db: DatabaseManager, history: HistoryManager):
        self.db = db
        self.history = history

    def toggle_episode(
        self,
        episode_id: int,
        watched: bool = True,
        actual_minutes: int | None = None,
        rewatch: bool = False,
        notes: str | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        return self.history.toggle_episode(
            episode_id=episode_id,
            watched=watched,
            actual_minutes=actual_minutes,
            rewatch=rewatch,
            notes=notes,
            user_id=user_id,
        )

    def mark_season_watched(self, title_id: int, season_number: int, user_id: int | None = None) -> dict[str, Any]:
        res = self.history.mark_season_watched(title_id, season_number, user_id=user_id)
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                "UPDATE seasons SET watch_status = 'watched' WHERE title_id = ? AND season_number = ?",
                (title_id, season_number),
            )
        return res

    def get_season_completion(self, title_id: int, season_number: int, user_id: int | None = None) -> dict[str, Any]:
        """Compute completion percentage strictly from actual episode records."""
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            rows = self.db.fetchall(
                conn,
                """
                SELECT e.id, COALESCE(wp.watched, 0) AS watched
                FROM episodes e
                LEFT JOIN watch_progress wp ON wp.episode_id = e.id AND wp.user_id = ?
                WHERE e.title_id = ? AND e.season_number = ?
                """,
                (uid, title_id, season_number),
            )
        total = len(rows)
        watched = sum(1 for r in rows if r["watched"])
        pct = round((watched / total) * 100.0, 1) if total > 0 else 0.0
        return {"title_id": title_id, "season_number": season_number, "total_episodes": total, "watched_episodes": watched, "completion_percentage": pct}

    def sync_new_seasons_preserving_progress(
        self,
        title_id: int,
        seasons_data: list[dict[str, Any]],
        released_numbers: list[int],
    ) -> dict[str, Any]:
        """Add newly detected seasons/episodes without overwriting any existing episode or season progress."""
        new_released: list[int] = []
        new_upcoming: list[int] = []
        with self.db.transaction() as conn:
            existing_seasons = {
                int(r["season_number"]): r
                for r in self.db.fetchall(conn, "SELECT * FROM seasons WHERE title_id = ?", (title_id,))
            }
            for s in seasons_data:
                snum = int(s.get("season_number", 0))
                eps = s.get("episodes") or []
                if snum not in existing_seasons:
                    default_status = "pending" if snum in released_numbers else ("special" if snum == 0 else "upcoming")
                    cur = self.db.execute(
                        conn,
                        """
                        INSERT INTO seasons (title_id, season_number, name, overview, air_date, poster_url, episode_count, watch_status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (title_id, snum, s.get("name") or f"Season {snum}", s.get("overview"), s.get("air_date"), s.get("poster_url"), len(eps), default_status),
                    )
                    season_id = int(cur.lastrowid)
                    if snum in released_numbers:
                        new_released.append(snum)
                    elif snum > 0:
                        new_upcoming.append(snum)
                else:
                    season_id = int(existing_seasons[snum]["id"])
                    self.db.execute(
                        conn,
                        "UPDATE seasons SET episode_count = MAX(episode_count, ?), air_date = COALESCE(?, air_date) WHERE id = ?",
                        (len(eps), s.get("air_date"), season_id),
                    )

                for ep in eps:
                    ep_num = int(ep["episode_number"])
                    exists_ep = self.db.fetchone(
                        conn,
                        "SELECT id FROM episodes WHERE title_id = ? AND season_number = ? AND episode_number = ?",
                        (title_id, snum, ep_num),
                    )
                    if not exists_ep:
                        self.db.execute(
                            conn,
                            """
                            INSERT INTO episodes (title_id, season_id, season_number, episode_number, name, overview, air_date, runtime_minutes, runtime_seconds, still_url)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                title_id,
                                season_id,
                                snum,
                                ep_num,
                                ep.get("name") or f"Episode {ep_num}",
                                ep.get("overview"),
                                ep.get("air_date"),
                                ep.get("runtime_minutes"),
                                (int(ep["runtime_minutes"]) * 60) if ep.get("runtime_minutes") else None,
                                ep.get("still_url"),
                            ),
                        )
        return {"new_released_seasons": new_released, "new_upcoming_seasons": new_upcoming}
