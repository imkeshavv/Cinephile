"""RecommendationEngine: Multi-category personalized recommendations grounded in Cinema DNA."""
from __future__ import annotations

import json
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe
from app.services.taste_analyzer import TasteAnalyzer


class RecommendationEngine:
    CATEGORIES = [
        "Taste Match",
        "Director Match",
        "Story Match",
        "Hidden Gems",
        "Discovery Mode",
        "Related to My Favorites",
        "Continue Watching",
    ]

    def __init__(self, db: DatabaseManager, taste_analyzer: TasteAnalyzer, provider_svc: Any = None):
        self.db = db
        self.taste_analyzer = taste_analyzer
        self.provider_svc = provider_svc

    def generate_recommendations(
        self,
        category: str | None = None,
        genre_filter: str | None = None,
        media_type_filter: str | None = None,
        include_watched: bool = False,
        limit: int = 20,
        user_id: int | None = None,
        allow_internet: bool = True,
        precomputed_dna: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        dna = precomputed_dna if precomputed_dna is not None else self.taste_analyzer.compute_cinema_dna(user_id=user_id, persist=True)
        strong_genres = {g["genre"].lower(): g["watch_count"] for g in dna["frequently_watched_genres"]}
        high_rated_genres = {g["genre"].lower(): g["avg_rating"] for g in dna["highly_rated_genres"]}
        fav_directors = {d["name"].lower(): d for d in dna["favorite_directors"]}
        dna_themes = {t["theme"].lower() for t in dna["themes"]}

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            watched_titles = self.db.fetchall(
                conn,
                """
                SELECT t.id, t.title, li.is_favorite, rr.rating
                FROM titles t
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = ?
                WHERE li.status = 'watched'
                """,
                (uid, uid),
            )
            favorite_ids = {w["id"] for w in watched_titles if w.get("is_favorite")}

            candidates = self.db.fetchall(
                conn,
                """
                SELECT t.*, li.status, li.is_favorite, li.in_watchlist
                FROM titles t
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                """,
                (uid,),
            )

            feedback_rows = self.db.fetchall(
                conn,
                "SELECT title_id, feedback_type FROM recommendation_feedback WHERE user_id = ? AND title_id IS NOT NULL ORDER BY id ASC",
                (uid,),
            )
            feedback_map: dict[int, str] = {int(f["title_id"]): f["feedback_type"] for f in feedback_rows}

            filtered_candidates: list[dict[str, Any]] = []
            for cand in candidates:
                tid = cand["id"]
                status = cand["status"]
                fb = feedback_map.get(tid)
                if fb in ("not_interested", "already_watched"):
                    continue
                if not include_watched and status == "watched":
                    continue
                if media_type_filter and cand.get("media_type") != media_type_filter:
                    continue
                filtered_candidates.append(cand)

            cand_ids = [c["id"] for c in filtered_candidates]
            genres_by_tid: dict[int, list[str]] = {tid: [] for tid in cand_ids}
            directors_by_tid: dict[int, list[str]] = {tid: [] for tid in cand_ids}
            related_by_tid: dict[int, list[str]] = {tid: [] for tid in cand_ids}
            if cand_ids:
                placeholders = ",".join("?" for _ in cand_ids)
                for r in self.db.fetchall(
                    conn,
                    f"SELECT tg.title_id, g.name FROM genres g "
                    f"JOIN title_genres tg ON tg.genre_id = g.id WHERE tg.title_id IN ({placeholders})",
                    tuple(cand_ids),
                ):
                    genres_by_tid[r["title_id"]].append(r["name"])
                for r in self.db.fetchall(
                    conn,
                    f"SELECT tc.title_id, p.name FROM people p "
                    f"JOIN title_credits tc ON tc.person_id = p.id "
                    f"WHERE tc.title_id IN ({placeholders}) AND tc.role_type = 'director'",
                    tuple(cand_ids),
                ):
                    directors_by_tid[r["title_id"]].append(r["name"])
                for r in self.db.fetchall(
                    conn,
                    f"""
                    SELECT r.source_title_id, r.target_title_id, ts.title AS source_title, tt.title AS target_title
                    FROM title_relationships r
                    JOIN titles ts ON ts.id = r.source_title_id
                    JOIN titles tt ON tt.id = r.target_title_id
                    WHERE r.source_title_id IN ({placeholders}) OR r.target_title_id IN ({placeholders})
                    """,
                    tuple(cand_ids + cand_ids),
                ):
                    src_id, tgt_id = r["source_title_id"], r["target_title_id"]
                    if src_id in related_by_tid and tgt_id != src_id:
                        related_by_tid[src_id].append(r["target_title"])
                    if tgt_id in related_by_tid and src_id != tgt_id:
                        related_by_tid[tgt_id].append(r["source_title"])

            results: list[dict[str, Any]] = []
            for cand in filtered_candidates:
                tid = cand["id"]
                status = cand["status"]
                fb = feedback_map.get(tid)
                c_genres = genres_by_tid.get(tid, [])
                if genre_filter and genre_filter.lower() not in [g.lower() for g in c_genres]:
                    continue

                c_directors = directors_by_tid.get(tid, [])
                c_themes = json_loads_safe(cand.get("themes_json"), [])
                related_fav_names = related_by_tid.get(tid, [])

                genre_overlap = [g for g in c_genres if g.lower() in strong_genres or g.lower() in high_rated_genres]
                dir_overlap = [d for d in c_directors if d.lower() in fav_directors]
                theme_overlap = [th for th in c_themes if th.lower() in dna_themes]

                score = 45.0
                score += min(28.0, len(genre_overlap) * 14.0)
                score += min(18.0, len(dir_overlap) * 18.0)
                score += min(10.0, len(theme_overlap) * 5.0)
                if cand.get("external_rating"):
                    score += min(6.0, max(0.0, (float(cand["external_rating"]) - 6.5) * 2.0))
                if fb == "like":
                    score += 10.0
                elif fb == "dislike":
                    score -= 22.0
                score = round(max(1.0, min(99.0, score)), 1)

                if status == "watching":
                    rec_cat = "Continue Watching"
                    reason = "You have an active in-progress viewing session for this title."
                elif dir_overlap:
                    rec_cat = "Director Match"
                    d_info = fav_directors[dir_overlap[0].lower()]
                    reason = f"Directed by {dir_overlap[0]}, whose work you've watched ({', '.join(d_info['watched_titles'][:2])})."
                elif related_fav_names and any(w["title"] in related_fav_names for w in watched_titles if w["id"] in favorite_ids):
                    rec_cat = "Related to My Favorites"
                    reason = f"Connected to your favorite title(s): {', '.join(related_fav_names[:2])}."
                elif theme_overlap:
                    rec_cat = "Story Match"
                    reason = f"Shares recurring themes from your watched history: {', '.join(theme_overlap[:3])}."
                elif genre_overlap:
                    rec_cat = "Taste Match"
                    reason = f"Matches your top genres ({', '.join(genre_overlap[:3])}) in Cinema DNA."
                elif cand.get("external_rating") and float(cand["external_rating"]) >= 7.5:
                    rec_cat = "Hidden Gems"
                    reason = "Highly rated title in your library outside your most frequent genres."
                else:
                    rec_cat = "Discovery Mode"
                    reason = "Fresh territory to expand beyond your established viewing patterns."

                if category and rec_cat.lower() != category.lower():
                    continue

                similar_watched = [w["title"] for w in watched_titles[:3]]
                results.append(
                    {
                        "title_id": tid,
                        "title": cand["title"],
                        "media_type": cand["media_type"],
                        "release_year": cand["release_year"],
                        "genres": c_genres,
                        "runtime_minutes": cand["official_runtime_minutes"],
                        "poster_url": cand["poster_url"],
                        "category": rec_cat,
                        "match_score": score,
                        "match_score_note": "Preference similarity score (0-100), not a guaranteed enjoyment probability.",
                        "explanation": reason,
                        "similar_watched_titles": similar_watched,
                        "watch_status": status,
                        "director_or_franchise": dir_overlap[0] if dir_overlap else (related_fav_names[0] if related_fav_names else None),
                    }
                )

            results.sort(key=lambda x: (x["category"] == "Continue Watching", x["match_score"]), reverse=True)

            # Load previously shown/dismissed recommendation history for deduplication & refresh rotation
            hist_rows = self.db.fetchall(
                conn,
                "SELECT external_key, dismissed FROM recommendation_history WHERE user_id = ?",
                (uid,),
            )
            dismissed_keys = {r["external_key"] for r in hist_rows if r.get("dismissed")}
            shown_keys = {r["external_key"] for r in hist_rows}

            # Supplement with fresh internet recommendations based on Cinema DNA (strictly excluding watched/library titles)
            if allow_internet and len(results) < limit and self.provider_svc is not None:
                excluded_titles = {(c.get("title") or "").strip().lower().replace("&", "and") for c in candidates}
                excluded_titles.update((w.get("title") or "").strip().lower().replace("&", "and") for w in watched_titles)
                top_genres = [genre_filter] if genre_filter else list(high_rated_genres.keys())[:2] + list(strong_genres.keys())[:2]
                top_dirs = list(fav_directors.keys())[:1]
                search_terms: list[tuple[str, str]] = []
                for g in top_genres:
                    if g and not any(g.lower() == x[0].lower() for x in search_terms):
                        search_terms.append((g, f"genre '{g}'"))
                for d_name in top_dirs:
                    if d_name:
                        search_terms.append((d_name, f"director '{d_name}'"))
                if not search_terms:
                    search_terms = [("thriller", "popular picks"), ("sci-fi", "top sci-fi"), ("drama", "critically acclaimed")]

                seen_internet: set[str] = set()
                unseen_picks: list[dict[str, Any]] = []
                repeat_picks: list[dict[str, Any]] = []
                for q_term, basis_label in search_terms[:3]:
                    ext = self.provider_svc.search_all_providers(q_term, media_type=media_type_filter)
                    for item in ext.get("results", []):
                        tname = (item.get("title") or "").strip()
                        tkey = tname.lower().replace("&", "and")
                        ext_key = f"{item.get('provider') or 'ext'}:{item.get('external_id') or tkey}"
                        if not tname or tkey in excluded_titles or tkey in seen_internet or ext_key in dismissed_keys:
                            continue
                        seen_internet.add(tkey)
                        liked_ref = [w["title"] for w in watched_titles[:2]]
                        rec_obj = {
                            "title_id": None,
                            "external_key": ext_key,
                            "title": tname,
                            "media_type": item.get("media_type") or "movie",
                            "release_year": item.get("release_year"),
                            "genres": item.get("genres") or ([genre_filter] if genre_filter else []),
                            "runtime_minutes": item.get("official_runtime_minutes"),
                            "poster_url": item.get("poster_url"),
                            "category": "Discovery Mode",
                            "match_score": 84,
                            "match_score_note": "Internet discovery match grounded in your Cinema DNA.",
                            "explanation": f"Fresh unwatched internet pick matching your {basis_label} taste.",
                            "similar_watched_titles": liked_ref,
                            "watch_status": "not_in_library",
                            "source": item.get("provider") or "internet",
                            "director_or_franchise": top_dirs[0] if top_dirs else None,
                        }
                        if ext_key in shown_keys:
                            repeat_picks.append(rec_obj)
                        else:
                            unseen_picks.append(rec_obj)
                for pick in unseen_picks + repeat_picks:
                    results.append(pick)
                    if len(results) >= limit:
                        break

            # Deduplicate final recommendations across normalized title spellings
            deduped: list[dict[str, Any]] = []
            seen_final: set[str] = set()
            for r in results:
                norm = (r.get("title") or "").strip().lower().replace("&", "and")
                if norm in seen_final:
                    continue
                seen_final.add(norm)
                ek = r.get("external_key") or f"title:{norm}"
                if ek in dismissed_keys:
                    continue
                deduped.append(r)
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO recommendation_history (user_id, external_key, title_name, dismissed) VALUES (?, ?, ?, 0)",
                    (uid, ek, r.get("title") or ""),
                )

            trimmed = deduped[:limit]

            self.db.execute(conn, "DELETE FROM recommendations WHERE user_id = ?", (uid,))
            for r in trimmed:
                if r.get("title_id") is None:
                    continue
                self.db.execute(
                    conn,
                    """
                    INSERT INTO recommendations (
                        user_id, title_id, title_name, media_type, release_year, genres_json,
                        runtime_minutes, poster_url, category, match_score, explanation,
                        similar_watched_json, director_or_franchise
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uid, r["title_id"], r["title"], r["media_type"], r["release_year"],
                        json.dumps(r["genres"]), r["runtime_minutes"], r["poster_url"],
                        r["category"], r["match_score"], r["explanation"],
                        json.dumps(r["similar_watched_titles"]), r["director_or_franchise"],
                    ),
                )

        return {
            "categories": self.CATEGORIES,
            "based_on_watched_count": dna["based_on_watched_count"],
            "recommendations": trimmed,
        }
