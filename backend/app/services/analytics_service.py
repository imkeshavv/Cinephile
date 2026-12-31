"""AnalyticsService: Real database-driven cinema analytics, trends, streaks, and activity calendar."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe


class AnalyticsService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def get_overview(self, year: int | None = None, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)

            movies_watched = self.db.fetchone(
                conn,
                "SELECT COUNT(*) AS cnt FROM library_items li JOIN titles t ON t.id = li.title_id "
                "WHERE li.user_id = ? AND t.media_type = 'movie' AND li.status = 'watched'",
                (uid,),
            )["cnt"]
            series_watched = self.db.fetchone(
                conn,
                "SELECT COUNT(*) AS cnt FROM library_items li JOIN titles t ON t.id = li.title_id "
                "WHERE li.user_id = ? AND t.media_type IN ('series', 'anime') AND li.status = 'watched'",
                (uid,),
            )["cnt"]
            episodes_watched = self.db.fetchone(
                conn,
                "SELECT COUNT(*) AS cnt FROM watch_progress WHERE user_id = ? AND watched = 1",
                (uid,),
            )["cnt"]

            sess_where = "user_id = ?"
            sess_params: list[Any] = [uid]
            if year:
                sess_where += " AND substr(watched_at, 1, 4) = ?"
                sess_params.append(str(year))

            sessions = self.db.fetchall(
                conn,
                f"SELECT watched_at, actual_minutes_watched FROM watch_sessions WHERE {sess_where} ORDER BY watched_at ASC",
                tuple(sess_params),
            )
            total_actual_minutes = sum(int(s.get("actual_minutes_watched") or 0) for s in sessions)
            total_sessions = len(sessions)

            monthly_minutes: dict[str, int] = defaultdict(int)
            monthly_sessions: dict[str, int] = defaultdict(int)
            yearly_minutes: dict[str, int] = defaultdict(int)
            calendar_days: Counter[str] = Counter()

            for s in sessions:
                dt_str = (s.get("watched_at") or "")[:10]
                if len(dt_str) >= 7:
                    ym = dt_str[:7]
                    yr = dt_str[:4]
                    mins = int(s.get("actual_minutes_watched") or 0)
                    monthly_minutes[ym] += mins
                    monthly_sessions[ym] += 1
                    yearly_minutes[yr] += mins
                    calendar_days[dt_str] += 1

            unique_days = sorted({date.fromisoformat(d) for d in calendar_days.keys() if len(d) == 10})
            longest_streak = 0
            current_streak = 0
            prev = None
            for d in unique_days:
                if prev and (d - prev).days == 1:
                    current_streak += 1
                else:
                    current_streak = 1
                longest_streak = max(longest_streak, current_streak)
                prev = d

            watched_titles = self.db.fetchall(
                conn,
                """
                SELECT t.id, t.release_year, t.languages_json, t.countries_json, rr.rating
                FROM titles t
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = ?
                WHERE li.status = 'watched'
                """,
                (uid, uid),
            )
            decade_dist: Counter[str] = Counter()
            lang_dist: Counter[str] = Counter()
            country_dist: Counter[str] = Counter()
            rating_dist: Counter[str] = Counter()
            genre_counts: Counter[str] = Counter()
            genre_ratings: dict[str, list[float]] = defaultdict(list)
            director_counts: Counter[str] = Counter()
            actor_counts: Counter[str] = Counter()

            watched_ids = [wt["id"] for wt in watched_titles]
            genres_by_tid: dict[int, list[str]] = {tid: [] for tid in watched_ids}
            credits_by_tid: dict[int, list[dict[str, Any]]] = {tid: [] for tid in watched_ids}
            if watched_ids:
                placeholders = ",".join("?" for _ in watched_ids)
                for g in self.db.fetchall(
                    conn,
                    f"SELECT tg.title_id, g.name FROM genres g "
                    f"JOIN title_genres tg ON tg.genre_id = g.id WHERE tg.title_id IN ({placeholders})",
                    tuple(watched_ids),
                ):
                    genres_by_tid[g["title_id"]].append(g["name"])
                for cr in self.db.fetchall(
                    conn,
                    f"SELECT tc.title_id, p.name, tc.role_type FROM people p "
                    f"JOIN title_credits tc ON tc.person_id = p.id WHERE tc.title_id IN ({placeholders})",
                    tuple(watched_ids),
                ):
                    credits_by_tid[cr["title_id"]].append(cr)

            for wt in watched_titles:
                tid = wt["id"]
                if wt.get("release_year"):
                    decade_dist[f"{(int(wt['release_year']) // 10) * 10}s"] += 1
                for l in json_loads_safe(wt.get("languages_json"), []):
                    lang_dist[l] += 1
                for c in json_loads_safe(wt.get("countries_json"), []):
                    country_dist[c] += 1
                if wt.get("rating") is not None:
                    bucket = str(int(round(float(wt["rating"]))))
                    rating_dist[bucket] += 1

                for gname in genres_by_tid.get(tid, []):
                    genre_counts[gname] += 1
                    if wt.get("rating") is not None:
                        genre_ratings[gname].append(float(wt["rating"]))

                for cr in credits_by_tid.get(tid, []):
                    if cr["role_type"] == "director":
                        director_counts[cr["name"]] += 1
                    elif cr["role_type"] == "cast":
                        actor_counts[cr["name"]] += 1

            rewatch_total = self.db.fetchone(
                conn, "SELECT COUNT(*) AS cnt FROM rewatch_records WHERE user_id = ?", (uid,)
            )["cnt"]

        return {
            "kpis": {
                "total_movies_watched": int(movies_watched),
                "total_series_watched": int(series_watched),
                "total_episodes_watched": int(episodes_watched),
                "total_viewing_sessions": total_sessions,
                "total_actual_viewing_minutes": total_actual_minutes,
                "total_actual_viewing_hours": round(total_actual_minutes / 60.0, 1),
                "total_rewatches": int(rewatch_total),
                "longest_watch_streak_days": longest_streak,
                "current_watch_streak_days": current_streak,
            },
            "monthly_activity": [
                {"month": m, "minutes": monthly_minutes[m], "hours": round(monthly_minutes[m] / 60.0, 1), "sessions": monthly_sessions[m]}
                for m in sorted(monthly_minutes.keys())
            ],
            "yearly_activity": [
                {"year": y, "minutes": yearly_minutes[y], "hours": round(yearly_minutes[y] / 60.0, 1)}
                for y in sorted(yearly_minutes.keys())
            ],
            "most_watched_genres": [{"genre": g, "count": c} for g, c in genre_counts.most_common(10)],
            "highest_rated_genres": sorted(
                [{"genre": g, "avg_rating": round(sum(v) / len(v), 2), "count": len(v)} for g, v in genre_ratings.items()],
                key=lambda x: x["avg_rating"],
                reverse=True,
            )[:10],
            "top_directors": [{"name": n, "count": c} for n, c in director_counts.most_common(10)],
            "top_actors": [{"name": n, "count": c} for n, c in actor_counts.most_common(10)],
            "decade_distribution": [{"decade": d, "count": c} for d, c in sorted(decade_dist.items())],
            "language_distribution": [{"language": l, "count": c} for l, c in lang_dist.most_common(10)],
            "country_distribution": [{"country": c, "count": cnt} for c, cnt in country_dist.most_common(10)],
            "rating_distribution": [{"rating": r, "count": rating_dist[r]} for r in sorted(rating_dist.keys(), key=int)],
            "activity_calendar": [{"date": d, "sessions": c} for d, c in sorted(calendar_days.items())],
        }
