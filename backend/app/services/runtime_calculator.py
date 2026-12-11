"""RuntimeCalculator: Accurate separation of official runtime, actual viewing time, sessions, and estimates."""
from __future__ import annotations

from typing import Any

from app.db.database import DatabaseManager


class RuntimeCalculator:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def calculate_title_runtime(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            title = self.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (title_id,))
            if not title:
                raise ValueError(f"Title {title_id} not found")

            sessions = self.db.fetchall(
                conn,
                "SELECT * FROM watch_sessions WHERE user_id = ? AND title_id = ?",
                (uid, title_id),
            )
            events = self.db.fetchall(
                conn,
                "SELECT * FROM viewing_events WHERE user_id = ? AND title_id = ? AND status = 'completed'",
                (uid, title_id),
            )

            actual_minutes = sum(int(s.get("actual_minutes_watched") or 0) for s in sessions)
            session_count = len(sessions)
            avg_session_minutes = round(actual_minutes / session_count, 1) if session_count else 0.0

            if title["media_type"] == "movie":
                official_runtime = title.get("official_runtime_minutes")
                remaining = None
                if official_runtime is not None:
                    # If currently watching in an active viewing event, compute remaining for that event
                    active_event = self.db.fetchone(
                        conn,
                        "SELECT total_actual_minutes FROM viewing_events WHERE user_id = ? AND title_id = ? AND status = 'in_progress' ORDER BY id DESC LIMIT 1",
                        (uid, title_id),
                    )
                    if active_event:
                        remaining = max(0, official_runtime - int(active_event["total_actual_minutes"] or 0))
                    elif events:
                        remaining = 0
                    else:
                        remaining = official_runtime
                return {
                    "title_id": title_id,
                    "media_type": "movie",
                    "official_runtime_minutes": official_runtime,
                    "runtime_is_unknown": official_runtime is None,
                    "remaining_unwatched_minutes": remaining,
                    "actual_viewing_minutes": actual_minutes,
                    "viewing_session_count": session_count,
                    "completed_viewing_events": len(events),
                    "average_session_minutes": avg_session_minutes,
                }

            # Series / Anime calculation at episode & season level
            episodes = self.db.fetchall(
                conn,
                """
                SELECT e.id, e.season_number, e.episode_number, e.runtime_minutes,
                       COALESCE(wp.watched, 0) AS watched
                FROM episodes e
                LEFT JOIN watch_progress wp ON wp.episode_id = e.id AND wp.user_id = ?
                WHERE e.title_id = ?
                ORDER BY e.season_number, e.episode_number
                """,
                (uid, title_id),
            )

            known_total = 0
            unknown_ep_count = 0
            remaining_known = 0
            remaining_unknown_eps = 0
            watched_eps = 0
            season_breakdown: dict[int, dict[str, Any]] = {}

            for ep in episodes:
                snum = ep["season_number"]
                sb = season_breakdown.setdefault(
                    snum,
                    {
                        "season_number": snum,
                        "episode_count": 0,
                        "watched_episodes": 0,
                        "known_runtime_minutes": 0,
                        "unknown_runtime_episodes": 0,
                        "remaining_known_minutes": 0,
                    },
                )
                sb["episode_count"] += 1
                rt = ep.get("runtime_minutes")
                is_w = bool(ep.get("watched"))
                if is_w:
                    watched_eps += 1
                    sb["watched_episodes"] += 1
                if rt is not None:
                    known_total += rt
                    sb["known_runtime_minutes"] += rt
                    if not is_w:
                        remaining_known += rt
                        sb["remaining_known_minutes"] += rt
                else:
                    unknown_ep_count += 1
                    sb["unknown_runtime_episodes"] += 1
                    if not is_w:
                        remaining_unknown_eps += 1

            # Estimate remaining runtime ONLY clearly labeled when unknown episodes exist
            avg_known_ep_rt = (
                round(known_total / (len(episodes) - unknown_ep_count), 1)
                if (len(episodes) - unknown_ep_count) > 0
                else (title.get("official_runtime_minutes") or None)
            )
            estimated_additional = (
                round(remaining_unknown_eps * avg_known_ep_rt)
                if (remaining_unknown_eps > 0 and avg_known_ep_rt)
                else 0
            )
            effective_total_rt: int | None = known_total if known_total > 0 else (
                round(len(episodes) * avg_known_ep_rt) if (len(episodes) > 0 and avg_known_ep_rt) else None
            )
            effective_remaining_rt: int | None = (
                remaining_known
                if (known_total > 0 and remaining_unknown_eps == 0)
                else (remaining_known + estimated_additional if effective_total_rt is not None else None)
            )
            estimated_sessions_to_finish = (
                round((remaining_known + estimated_additional) / avg_session_minutes, 1)
                if avg_session_minutes > 0 and (remaining_known + estimated_additional) > 0
                else None
            )

            return {
                "title_id": title_id,
                "media_type": title["media_type"],
                "total_episodes": len(episodes),
                "episodes_watched": watched_eps,
                "episodes_remaining": len(episodes) - watched_eps,
                "total_official_runtime_minutes": effective_total_rt,
                "runtime_is_unknown": effective_total_rt is None,
                "unknown_runtime_episodes": unknown_ep_count,
                "remaining_unwatched_exact_minutes": effective_remaining_rt,
                "remaining_unknown_episodes": remaining_unknown_eps,
                "estimated_remaining_total_minutes": remaining_known + estimated_additional,
                "remaining_includes_estimate": remaining_unknown_eps > 0,
                "actual_viewing_minutes": actual_minutes,
                "viewing_session_count": session_count,
                "completed_viewing_events": len(events),
                "average_session_minutes": avg_session_minutes,
                "estimated_sessions_to_finish": estimated_sessions_to_finish,
                "seasons": [season_breakdown[k] for k in sorted(season_breakdown.keys())],
            }
