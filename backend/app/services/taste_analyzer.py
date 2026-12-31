"""TasteAnalyzer (Cinema DNA): Dynamic personal taste profile from real watched/rated history only."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe


class TasteAnalyzer:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def compute_cinema_dna(self, user_id: int | None = None, persist: bool = True) -> dict[str, Any]:
        """Analyze ONLY actually watched/completed or rated titles.
        Unwatched library/watchlist titles are explicitly excluded from taste signals.
        """
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            watched_rows = self.db.fetchall(
                conn,
                """
                SELECT DISTINCT t.*, li.status, li.is_favorite, rr.rating, rr.review_text
                FROM titles t
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = ?
                WHERE li.status = 'watched'
                   OR EXISTS (SELECT 1 FROM viewing_events ve WHERE ve.user_id = ? AND ve.title_id = t.id AND ve.status = 'completed')
                """,
                (uid, uid, uid),
            )

            genre_counts: Counter[str] = Counter()
            genre_ratings: dict[str, list[float]] = defaultdict(list)
            director_counts: Counter[str] = Counter()
            director_ratings: dict[str, list[float]] = defaultdict(list)
            director_titles: dict[str, list[str]] = defaultdict(list)
            actor_counts: Counter[str] = Counter()
            decade_counts: Counter[str] = Counter()
            language_counts: Counter[str] = Counter()
            country_counts: Counter[str] = Counter()
            theme_counts: Counter[str] = Counter()
            storytelling_counts: Counter[str] = Counter()
            movie_runtimes: list[int] = []

            watched_ids = [row["id"] for row in watched_rows]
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
                for c in self.db.fetchall(
                    conn,
                    f"SELECT tc.title_id, p.name, tc.role_type FROM people p "
                    f"JOIN title_credits tc ON tc.person_id = p.id WHERE tc.title_id IN ({placeholders})",
                    tuple(watched_ids),
                ):
                    credits_by_tid[c["title_id"]].append(c)

            for row in watched_rows:
                tid = row["id"]
                rating = row.get("rating")
                if row.get("release_year"):
                    decade = f"{(int(row['release_year']) // 10) * 10}s"
                    decade_counts[decade] += 1
                if row["media_type"] == "movie" and row.get("official_runtime_minutes"):
                    movie_runtimes.append(int(row["official_runtime_minutes"]))
                langs = json_loads_safe(row.get("languages_json"), [])
                for lang in langs:
                    language_counts[lang] += 1
                if not langs and row.get("original_language"):
                    language_counts[row["original_language"]] += 1
                for ctry in json_loads_safe(row.get("countries_json"), []):
                    country_counts[ctry] += 1
                for th in json_loads_safe(row.get("themes_json"), []):
                    theme_counts[th] += 1
                for st in json_loads_safe(row.get("storytelling_tags_json"), []):
                    storytelling_counts[st] += 1

                for gname in genres_by_tid.get(tid, []):
                    genre_counts[gname] += 1
                    if rating is not None:
                        genre_ratings[gname].append(float(rating))

                for c in credits_by_tid.get(tid, []):
                    if c["role_type"] == "director":
                        director_counts[c["name"]] += 1
                        director_titles[c["name"]].append(row["title"])
                        if rating is not None:
                            director_ratings[c["name"]].append(float(rating))
                    elif c["role_type"] == "cast":
                        actor_counts[c["name"]] += 1

            frequently_watched_genres = [
                {
                    "genre": g,
                    "watch_count": cnt,
                    "avg_rating": round(sum(genre_ratings[g]) / len(genre_ratings[g]), 2) if genre_ratings[g] else None,
                }
                for g, cnt in genre_counts.most_common(10)
            ]

            highly_rated_genres = sorted(
                [
                    {
                        "genre": g,
                        "avg_rating": round(sum(vals) / len(vals), 2),
                        "rated_count": len(vals),
                        "watch_count": genre_counts[g],
                    }
                    for g, vals in genre_ratings.items()
                    if vals
                ],
                key=lambda x: (x["avg_rating"], x["rated_count"]),
                reverse=True,
            )[:10]

            # Classify preferences into strong, weak, experimental
            strong_prefs, weak_prefs, experimental = [], [], []
            for item in frequently_watched_genres:
                avg_r = item["avg_rating"]
                wc = item["watch_count"]
                if wc >= 2 and (avg_r is None or avg_r >= 7.5):
                    strong_prefs.append(item["genre"])
                elif wc == 1 and (avg_r is None or avg_r >= 7.0):
                    experimental.append(item["genre"])
                elif avg_r is not None and avg_r < 6.5:
                    weak_prefs.append(item["genre"])

            fav_directors = []
            for dname, cnt in director_counts.most_common(10):
                d_r = director_ratings[dname]
                avg_r = round(sum(d_r) / len(d_r), 2) if d_r else None
                fav_directors.append(
                    {
                        "name": dname,
                        "watched_count": cnt,
                        "avg_rating": avg_r,
                        "watched_titles": director_titles[dname][:5],
                    }
                )
            fav_directors.sort(key=lambda x: ((x["avg_rating"] or 0) * 0.6 + x["watched_count"] * 1.5), reverse=True)

            avg_runtime = round(sum(movie_runtimes) / len(movie_runtimes), 1) if movie_runtimes else None
            runtime_pref = (
                "Epic / Long-form (>140m)"
                if avg_runtime and avg_runtime >= 140
                else "Standard Feature (100-139m)"
                if avg_runtime and avg_runtime >= 100
                else "Compact (<100m)"
                if avg_runtime
                else "Insufficient watched movie data"
            )

            explanations = []
            if strong_prefs:
                explanations.append(
                    f"Strong preference for {', '.join(strong_prefs[:3])} based on repeated completed viewings and high ratings."
                )
            if fav_directors:
                top_d = fav_directors[0]
                explanations.append(
                    f"Recurring affinity for director {top_d['name']} ({top_d['watched_count']} watched: {', '.join(top_d['watched_titles'][:3])})."
                )
            if theme_counts:
                explanations.append(
                    f"Recurring thematic interests: {', '.join(t for t, _ in theme_counts.most_common(4))}."
                )
            if not watched_rows:
                explanations.append(
                    "No completed viewings yet. Unwatched library and watchlist titles are intentionally excluded from Cinema DNA."
                )

            profile = {
                "based_on_watched_count": len(watched_rows),
                "frequently_watched_genres": frequently_watched_genres,
                "highly_rated_genres": highly_rated_genres,
                "preference_tiers": {
                    "strong_preferences": strong_prefs,
                    "weak_preferences": weak_prefs,
                    "experimental_viewing": experimental,
                },
                "favorite_directors": fav_directors[:8],
                "favorite_actors": [{"name": a, "watched_count": c} for a, c in actor_counts.most_common(8)],
                "preferred_decades": [{"decade": d, "count": c} for d, c in decade_counts.most_common(6)],
                "preferred_languages": [{"language": l, "count": c} for l, c in language_counts.most_common(6)],
                "preferred_countries": [{"country": c, "count": cnt} for c, cnt in country_counts.most_common(6)],
                "themes": [{"theme": t, "count": c} for t, c in theme_counts.most_common(8)],
                "storytelling_preferences": [{"tag": s, "count": c} for s, c in storytelling_counts.most_common(8)],
                "preferred_runtime": {
                    "average_movie_minutes": avg_runtime,
                    "bucket": runtime_pref,
                },
                "why_this_profile": explanations,
            }

            if persist:
                self.db.execute(
                    conn,
                    """
                    INSERT INTO taste_profiles (user_id, profile_json, based_on_watched_count)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        profile_json = excluded.profile_json,
                        based_on_watched_count = excluded.based_on_watched_count,
                        updated_at = datetime('now')
                    """,
                    (uid, json.dumps(profile), len(watched_rows)),
                )

        return profile

    def explain_director_affinity(self, director_name: str, user_id: int | None = None) -> dict[str, Any]:
        """Answer questions like 'Why do I like Denis Villeneuve films?' using real history."""
        dna = self.compute_cinema_dna(user_id=user_id, persist=False)
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            rows = self.db.fetchall(
                conn,
                """
                SELECT t.title, t.release_year, t.themes_json, t.storytelling_tags_json, rr.rating, rr.review_text
                FROM titles t
                JOIN title_credits tc ON tc.title_id = t.id AND tc.role_type = 'director'
                JOIN people p ON p.id = tc.person_id
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = ?
                WHERE lower(p.name) LIKE ? AND li.status = 'watched'
                """,
                (uid, uid, f"%{director_name.lower()}%"),
            )
        if not rows:
            return {
                "director": director_name,
                "watched_count": 0,
                "explanation": f"You don't have any completed viewings directed by {director_name} in your history yet.",
            }
        ratings = [r["rating"] for r in rows if r.get("rating") is not None]
        avg_r = round(sum(ratings) / len(ratings), 2) if ratings else None
        themes = Counter()
        for r in rows:
            for th in json_loads_safe(r.get("themes_json"), []):
                themes[th] += 1
        top_themes = [t for t, _ in themes.most_common(4)]
        summary = (
            f"You have watched {len(rows)} title(s) by {director_name} "
            f"({', '.join(r['title'] for r in rows)})"
            + (f" with an average rating of {avg_r}/10." if avg_r is not None else ".")
        )
        if top_themes:
            summary += f" Shared thematic threads include {', '.join(top_themes)}."
        return {
            "director": director_name,
            "watched_count": len(rows),
            "avg_rating": avg_r,
            "watched_titles": [r["title"] for r in rows],
            "shared_themes": top_themes,
            "dna_strong_genres": dna["preference_tiers"]["strong_preferences"],
            "explanation": summary,
        }
