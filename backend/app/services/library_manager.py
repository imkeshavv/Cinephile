"""LibraryManager: Full CRUD for movies, TV series, seasons, episodes, statuses, lists, ratings."""
from __future__ import annotations

import json
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe
from app.services.metadata_reconciler import MetadataReconciler
from app.services.title_resolver import slugify

GENRE_COLORS = {
    "Sci-Fi": "#7c3aed",
    "Science Fiction": "#7c3aed",
    "Drama": "#2563eb",
    "Thriller": "#d97706",
    "Action": "#dc2626",
    "Crime": "#b91c1c",
    "Animation": "#059669",
    "Fantasy": "#9333ea",
    "Mystery": "#4f46e5",
    "Horror": "#991b1b",
    "Comedy": "#16a34a",
    "Adventure": "#ea580c",
    "Romance": "#db2777",
    "Documentary": "#0284c7",
}


class LibraryManager:
    def __init__(self, db: DatabaseManager, reconciler: MetadataReconciler):
        self.db = db
        self.reconciler = reconciler

    def _ensure_genre(self, conn: Any, name: str) -> int:
        row = self.db.fetchone(conn, "SELECT id FROM genres WHERE name = ?", (name,))
        if row:
            return int(row["id"])
        color = GENRE_COLORS.get(name, "#4b5563")
        return self.db.insert_returning_id(conn, "INSERT INTO genres (name, color_hex) VALUES (?, ?)", (name, color))

    def _ensure_person(self, conn: Any, name: str, dept: str | None = None, tmdb_id: str | None = None) -> int:
        row = self.db.fetchone(
            conn,
            "SELECT id FROM people WHERE name = ? AND COALESCE(known_for_department, '') = COALESCE(?, '')",
            (name, dept),
        )
        if row:
            return int(row["id"])
        return self.db.insert_returning_id(
            conn,
            "INSERT INTO people (name, known_for_department, external_tmdb_id) VALUES (?, ?, ?)",
            (name, dept, tmdb_id),
        )

    def find_duplicate(
        self,
        title: str,
        media_type: str,
        release_year: int | None = None,
        external_ids: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            if external_ids:
                for prov, eid in external_ids.items():
                    row = self.db.fetchone(
                        conn,
                        "SELECT t.* FROM titles t JOIN external_ids e ON e.title_id = t.id WHERE e.provider = ? AND e.external_id = ?",
                        (prov, str(eid)),
                    )
                    if row:
                        return row
            if release_year:
                row = self.db.fetchone(
                    conn,
                    "SELECT * FROM titles WHERE lower(title) = lower(?) AND media_type = ? AND release_year = ?",
                    (title.strip(), media_type, release_year),
                )
            else:
                row = self.db.fetchone(
                    conn,
                    "SELECT * FROM titles WHERE lower(title) = lower(?) AND media_type = ?",
                    (title.strip(), media_type),
                )
            return row

    def create_title(self, payload: dict[str, Any], user_id: int | None = None) -> dict[str, Any]:
        """Create a canonical title record and attach it to the user's library.
        Adding a title NEVER marks it as watched or liked automatically unless explicitly requested.
        """
        existing = self.find_duplicate(
            payload["title"],
            payload["media_type"],
            payload.get("release_year"),
            payload.get("external_ids"),
        )
        if existing:
            with self.db.transaction() as conn:
                uid = user_id or self.db.get_default_user_id(conn)
                existing_li = self.db.fetchone(
                    conn,
                    "SELECT id FROM library_items WHERE user_id = ? AND title_id = ?",
                    (uid, existing["id"]),
                )
                if existing_li:
                    return {
                        "created": False,
                        "duplicate": True,
                        "title": self.get_title_detail(existing["id"], uid),
                    }
                status = payload.get("status", "plan_to_watch")
                in_watchlist = 1 if (payload.get("in_watchlist") or status == "watchlist") else 0
                in_pending = 1 if (payload.get("in_pending") or status == "pending") else 0
                self.db.execute(
                    conn,
                    "INSERT INTO library_items (user_id, title_id, status, is_favorite, in_watchlist, in_pending, custom_notes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        uid,
                        existing["id"],
                        status,
                        1 if payload.get("is_favorite") else 0,
                        in_watchlist,
                        in_pending,
                        payload.get("custom_notes"),
                    ),
                )
            return {"created": True, "duplicate": False, "title": self.get_title_detail(existing["id"], user_id)}

        base_slug = slugify(payload["title"], payload.get("release_year"))
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            slug = base_slug
            suffix = 2
            while self.db.fetchone(conn, "SELECT id FROM titles WHERE slug = ?", (slug,)):
                slug = f"{base_slug}-{suffix}"
                suffix += 1

            title_id = self.db.insert_returning_id(
                conn,
                """
                INSERT INTO titles (
                    media_type, title, original_title, slug, release_date, release_year,
                    finale_date, series_status, official_runtime_minutes, overview, tagline,
                    poster_url, backdrop_url, original_language, languages_json, countries_json,
                    production_companies_json, budget, box_office, awards_json, themes_json,
                    storytelling_tags_json, external_rating, source_confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["media_type"],
                    payload["title"].strip(),
                    payload.get("original_title"),
                    slug,
                    payload.get("release_date"),
                    payload.get("release_year"),
                    payload.get("finale_date"),
                    payload.get("series_status"),
                    payload.get("official_runtime_minutes"),
                    payload.get("overview"),
                    payload.get("tagline"),
                    payload.get("poster_url"),
                    payload.get("backdrop_url"),
                    payload.get("original_language"),
                    json.dumps(payload.get("languages") or []),
                    json.dumps(payload.get("countries") or []),
                    json.dumps(payload.get("production_companies") or []),
                    payload.get("budget"),
                    payload.get("box_office"),
                    json.dumps(payload.get("awards") or []),
                    json.dumps(payload.get("themes") or []),
                    json.dumps(payload.get("storytelling_tags") or []),
                    payload.get("external_rating"),
                    payload.get("source_confidence", 1.0),
                ),
            )

            for prov, eid in (payload.get("external_ids") or {}).items():
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO external_ids (title_id, provider, external_id) VALUES (?, ?, ?)",
                    (title_id, prov, str(eid)),
                )

            for gname in payload.get("genres") or []:
                gid = self._ensure_genre(conn, gname)
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO title_genres (title_id, genre_id) VALUES (?, ?)",
                    (title_id, gid),
                )

            for c in payload.get("credits") or []:
                pid = self._ensure_person(conn, c["name"], c.get("role_type"), c.get("external_tmdb_id"))
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO title_credits (title_id, person_id, role_type, character_name, billing_order) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (title_id, pid, c.get("role_type", "cast"), c.get("character_name"), c.get("billing_order", 999)),
                )

            for s in payload.get("seasons") or []:
                eps = s.get("episodes") or []
                season_id = self.db.insert_returning_id(
                    conn,
                    "INSERT INTO seasons (title_id, season_number, name, overview, air_date, poster_url, episode_count) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        title_id,
                        s["season_number"],
                        s.get("name") or f"Season {s['season_number']}",
                        s.get("overview"),
                        s.get("air_date"),
                        s.get("poster_url"),
                        len(eps),
                    ),
                )
                for ep in eps:
                    self.db.execute(
                        conn,
                        "INSERT INTO episodes (title_id, season_id, season_number, episode_number, name, overview, air_date, runtime_minutes, still_url) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            title_id,
                            season_id,
                            s["season_number"],
                            ep["episode_number"],
                            ep["name"],
                            ep.get("overview"),
                            ep.get("air_date"),
                            ep.get("runtime_minutes"),
                            ep.get("still_url"),
                        ),
                    )

            status = payload.get("status", "plan_to_watch")
            in_watchlist = 1 if (payload.get("in_watchlist") or status == "watchlist") else 0
            in_pending = 1 if (payload.get("in_pending") or status == "pending") else 0
            self.db.execute(
                conn,
                "INSERT INTO library_items (user_id, title_id, status, is_favorite, in_watchlist, in_pending, custom_notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    uid,
                    title_id,
                    status,
                    1 if payload.get("is_favorite") else 0,
                    in_watchlist,
                    in_pending,
                    payload.get("custom_notes"),
                ),
            )

        return {"created": True, "duplicate": False, "title": self.get_title_detail(title_id, user_id)}

    def update_title(self, title_id: int, updates: dict[str, Any], user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            current = self.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (title_id,))
            if not current:
                raise ValueError(f"Title {title_id} not found")
            li_own = self.db.fetchone(
                conn, "SELECT id FROM library_items WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
            if not li_own:
                raise ValueError(f"Title {title_id} not found in your library")

            mark_manual = bool(updates.get("mark_manual_override", True))
            title_cols = {
                "title",
                "original_title",
                "release_date",
                "release_year",
                "finale_date",
                "series_status",
                "official_runtime_minutes",
                "overview",
                "poster_url",
                "backdrop_url",
            }
            json_cols = {
                "languages": "languages_json",
                "countries": "countries_json",
                "themes": "themes_json",
                "storytelling_tags": "storytelling_tags_json",
            }

            for col in title_cols:
                if col in updates and updates[col] is not None:
                    old_val = current.get(col)
                    new_val = updates[col]
                    if old_val != new_val:
                        self.db.execute(
                            conn,
                            f"UPDATE titles SET {col} = ?, updated_at = datetime('now') WHERE id = ?",
                            (new_val, title_id),
                        )
                        self.reconciler.record_field_change(
                            conn, title_id, col, old_val, new_val, "user_edit", is_manual_override=mark_manual
                        )

            for field, col in json_cols.items():
                if field in updates and updates[field] is not None:
                    old_val = json_loads_safe(current.get(col), [])
                    new_val = updates[field]
                    self.db.execute(
                        conn,
                        f"UPDATE titles SET {col} = ?, updated_at = datetime('now') WHERE id = ?",
                        (json.dumps(new_val), title_id),
                    )
                    self.reconciler.record_field_change(
                        conn, title_id, field, old_val, new_val, "user_edit", is_manual_override=mark_manual
                    )

            if "genres" in updates and updates["genres"] is not None:
                self.db.execute(conn, "DELETE FROM title_genres WHERE title_id = ?", (title_id,))
                for gname in updates["genres"]:
                    gid = self._ensure_genre(conn, gname)
                    self.db.execute(
                        conn, "INSERT OR IGNORE INTO title_genres (title_id, genre_id) VALUES (?, ?)", (title_id, gid)
                    )

            li = self.db.fetchone(
                conn, "SELECT * FROM library_items WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
            if not li:
                self.db.execute(
                    conn,
                    "INSERT INTO library_items (user_id, title_id, status) VALUES (?, ?, 'plan_to_watch')",
                    (uid, title_id),
                )
            for lfield in ("status", "is_favorite", "in_watchlist", "in_pending", "custom_notes"):
                if lfield in updates and updates[lfield] is not None:
                    val = int(updates[lfield]) if isinstance(updates[lfield], bool) else updates[lfield]
                    self.db.execute(
                        conn,
                        f"UPDATE library_items SET {lfield} = ?, updated_at = datetime('now') WHERE user_id = ? AND title_id = ?",
                        (val, uid, title_id),
                    )

        return self.get_title_detail(title_id, user_id)

    def repair_title_metadata(self, title_id: int, data: dict[str, Any]) -> dict[str, Any]:
        """Safely fill missing title/season/episode metadata without overwriting watch progress or sessions."""
        with self.db.transaction() as conn:
            row = self.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (title_id,))
            if not row:
                raise ValueError(f"Title {title_id} not found")
            manual = json_loads_safe(row.get("manual_overrides_json"), {})
            is_stub_date = (
                bool(row.get("release_date"))
                and str(row.get("release_date")).endswith("-01-01")
                and not row.get("poster_url")
                and not row.get("official_runtime_minutes")
                and "release_date" not in manual
            )
            new_release_date = data.get("release_date") if (is_stub_date and data.get("release_date")) else (row.get("release_date") or data.get("release_date"))
            langs = data.get("languages") or []
            existing_langs = json_loads_safe(row.get("languages_json"), [])
            new_langs_json = row.get("languages_json") if existing_langs else (json.dumps(langs) if langs else row.get("languages_json"))
            self.db.execute(
                conn,
                """
                UPDATE titles SET
                    release_date = ?,
                    release_year = COALESCE(release_year, ?),
                    finale_date = COALESCE(finale_date, ?),
                    series_status = COALESCE(series_status, ?),
                    official_runtime_minutes = COALESCE(official_runtime_minutes, ?),
                    overview = COALESCE(overview, ?),
                    poster_url = COALESCE(poster_url, ?),
                    backdrop_url = COALESCE(backdrop_url, ?),
                    original_language = COALESCE(original_language, ?),
                    languages_json = COALESCE(?, languages_json),
                    external_rating = COALESCE(external_rating, ?),
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    new_release_date,
                    data.get("release_year"),
                    data.get("finale_date"),
                    data.get("series_status"),
                    data.get("official_runtime_minutes"),
                    data.get("overview"),
                    data.get("poster_url"),
                    data.get("backdrop_url"),
                    data.get("original_language"),
                    new_langs_json,
                    data.get("external_rating"),
                    title_id,
                ),
            )
            for prov, eid in (data.get("external_ids") or {}).items():
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO external_ids (title_id, provider, external_id) VALUES (?, ?, ?)",
                    (title_id, prov, str(eid)),
                )
            for s in data.get("seasons") or []:
                snum = int(s["season_number"])
                eps = s.get("episodes") or []
                existing_s = self.db.fetchone(
                    conn,
                    "SELECT id FROM seasons WHERE title_id = ? AND season_number = ?",
                    (title_id, snum),
                )
                if existing_s:
                    season_id = int(existing_s["id"])
                    self.db.execute(
                        conn,
                        "UPDATE seasons SET episode_count = ?, air_date = COALESCE(air_date, ?) WHERE id = ?",
                        (len(eps), s.get("air_date"), season_id),
                    )
                else:
                    season_id = self.db.insert_returning_id(
                        conn,
                        "INSERT INTO seasons (title_id, season_number, name, overview, air_date, poster_url, episode_count) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            title_id,
                            snum,
                            s.get("name") or f"Season {snum}",
                            s.get("overview"),
                            s.get("air_date"),
                            s.get("poster_url"),
                            len(eps),
                        ),
                    )
                for ep in eps:
                    enum = int(ep["episode_number"])
                    existing_ep = self.db.fetchone(
                        conn,
                        "SELECT id FROM episodes WHERE title_id = ? AND season_number = ? AND episode_number = ?",
                        (title_id, snum, enum),
                    )
                    if existing_ep:
                        self.db.execute(
                            conn,
                            "UPDATE episodes SET runtime_minutes = COALESCE(runtime_minutes, ?), air_date = COALESCE(air_date, ?) WHERE id = ?",
                            (ep.get("runtime_minutes"), ep.get("air_date"), existing_ep["id"]),
                        )
                    else:
                        self.db.execute(
                            conn,
                            "INSERT INTO episodes (title_id, season_id, season_number, episode_number, name, overview, air_date, runtime_minutes, still_url) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                title_id,
                                season_id,
                                snum,
                                enum,
                                ep.get("name") or f"Episode {enum}",
                                ep.get("overview"),
                                ep.get("air_date"),
                                ep.get("runtime_minutes"),
                                ep.get("still_url"),
                            ),
                        )
        return self.get_title_detail(title_id)

    def delete_title(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        """Delete only the user's library entry and user-scoped progress/sessions, preserving global metadata & other users."""
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            row = self.db.fetchone(conn, "SELECT id, title, media_type FROM titles WHERE id = ?", (title_id,))
            if not row:
                raise ValueError(f"Title {title_id} not found")
            li = self.db.fetchone(
                conn,
                "SELECT id FROM library_items WHERE user_id = ? AND title_id = ?",
                (uid, title_id),
            )
            if not li:
                raise ValueError(f"Title '{row['title']}' is not in your library")

            self.db.execute(
                conn,
                "DELETE FROM custom_list_items WHERE title_id = ? AND list_id IN (SELECT id FROM custom_lists WHERE user_id = ?)",
                (title_id, uid),
            )
            for table in (
                "watch_progress",
                "viewing_events",
                "watch_sessions",
                "ratings_reviews",
                "rewatch_records",
                "recommendations",
                "library_items",
            ):
                self.db.execute(
                    conn,
                    f"DELETE FROM {table} WHERE user_id = ? AND title_id = ?",
                    (uid, title_id),
                )

            remaining = self.db.fetchone(
                conn,
                "SELECT id FROM library_items WHERE user_id = ? AND title_id = ?",
                (uid, title_id),
            )
            if remaining is not None:
                raise RuntimeError(f"Failed to verify deletion of '{row['title']}' from library")

        return {
            "deleted": True,
            "verified": True,
            "title_id": title_id,
            "user_id": uid,
            "title": row["title"],
            "media_type": row["media_type"],
        }

    def set_rating_review(
        self, title_id: int, rating: float | None, review_text: str | None, private_notes: str | None, is_spoiler: bool = False, user_id: int | None = None
    ) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            li_own = self.db.fetchone(
                conn, "SELECT id FROM library_items WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
            if not li_own:
                raise ValueError(f"Title {title_id} not found in your library")
            self.db.execute(
                conn,
                """
                INSERT INTO ratings_reviews (user_id, title_id, rating, review_text, private_notes, is_spoiler)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, title_id) DO UPDATE SET
                    rating = COALESCE(excluded.rating, ratings_reviews.rating),
                    review_text = COALESCE(excluded.review_text, ratings_reviews.review_text),
                    private_notes = COALESCE(excluded.private_notes, ratings_reviews.private_notes),
                    is_spoiler = excluded.is_spoiler,
                    updated_at = datetime('now')
                """,
                (uid, title_id, rating, review_text, private_notes, 1 if is_spoiler else 0),
            )
            row = self.db.fetchone(
                conn, "SELECT * FROM ratings_reviews WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
        return row or {}

    def list_library(
        self,
        media_type: str | None = None,
        status: str | None = None,
        genre: str | None = None,
        favorite_only: bool = False,
        watchlist_only: bool = False,
        pending_only: bool = False,
        year: int | None = None,
        search: str | None = None,
        sort_by: str = "updated_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 50,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            where = ["li.user_id = ?"]
            params: list[Any] = [uid]
            if media_type:
                where.append("t.media_type = ?")
                params.append(media_type)
            if status:
                where.append("li.status = ?")
                params.append(status)
            if favorite_only:
                where.append("li.is_favorite = 1")
            if watchlist_only:
                where.append("(li.in_watchlist = 1 OR li.status = 'watchlist')")
            if pending_only:
                where.append("(li.in_pending = 1 OR li.status = 'pending')")
            if year:
                where.append("t.release_year = ?")
                params.append(year)
            if search:
                where.append("(lower(t.title) LIKE ? OR lower(COALESCE(t.original_title, '')) LIKE ?)")
                like = f"%{search.lower()}%"
                params.extend([like, like])
            if genre:
                where.append(
                    "EXISTS (SELECT 1 FROM title_genres tg JOIN genres g ON g.id = tg.genre_id WHERE tg.title_id = t.id AND lower(g.name) = lower(?))"
                )
                params.append(genre)

            where_sql = " AND ".join(where)
            sort_map = {
                "updated_at": "li.updated_at",
                "added_at": "li.added_at",
                "title": "t.title",
                "release_year": "t.release_year",
                "rating": "COALESCE(rr.rating, -1)",
                "runtime": "COALESCE(t.official_runtime_minutes, 0)",
            }
            order_col = sort_map.get(sort_by, "li.updated_at")
            direction = "ASC" if sort_dir.lower() == "asc" else "DESC"

            total_row = self.db.fetchone(
                conn,
                f"SELECT COUNT(*) AS cnt FROM titles t JOIN library_items li ON li.title_id = t.id WHERE {where_sql}",
                tuple(params),
            )
            total = int(total_row["cnt"]) if total_row else 0
            offset = max(0, (page - 1) * page_size)

            rows = self.db.fetchall(
                conn,
                f"""
                SELECT t.*, li.status, li.is_favorite, li.in_watchlist, li.added_at, li.updated_at AS library_updated_at,
                       rr.rating AS user_rating, rr.review_text
                FROM titles t
                JOIN library_items li ON li.title_id = t.id
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = li.user_id
                WHERE {where_sql}
                ORDER BY {order_col} {direction}, t.id DESC
                LIMIT ? OFFSET ?
                """,
                tuple(params + [page_size, offset]),
            )

            items = []
            title_ids = [r["id"] for r in rows]
            genres_by_tid: dict[int, list[dict[str, Any]]] = {tid: [] for tid in title_ids}
            directors_by_tid: dict[int, list[str]] = {tid: [] for tid in title_ids}
            if title_ids:
                placeholders = ",".join("?" for _ in title_ids)
                for g in self.db.fetchall(
                    conn,
                    f"SELECT tg.title_id, g.name, g.color_hex FROM genres g "
                    f"JOIN title_genres tg ON tg.genre_id = g.id WHERE tg.title_id IN ({placeholders})",
                    tuple(title_ids),
                ):
                    genres_by_tid[g["title_id"]].append({"name": g["name"], "color_hex": g["color_hex"]})
                for d in self.db.fetchall(
                    conn,
                    f"SELECT tc.title_id, p.name FROM people p "
                    f"JOIN title_credits tc ON tc.person_id = p.id "
                    f"WHERE tc.title_id IN ({placeholders}) AND tc.role_type = 'director'",
                    tuple(title_ids),
                ):
                    directors_by_tid[d["title_id"]].append(d["name"])

            for r in rows:
                tid = r["id"]
                r["genres"] = genres_by_tid.get(tid, [])
                r["directors"] = directors_by_tid.get(tid, [])
                r["is_favorite"] = bool(r["is_favorite"])
                r["in_watchlist"] = bool(r["in_watchlist"])
                r["in_pending"] = bool(r.get("in_pending"))
                items.append(r)

        return {"total": total, "page": page, "page_size": page_size, "items": items}

    def get_title_detail(
        self, title_id: int, user_id: int | None = None, require_ownership: bool = False
    ) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            title = self.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (title_id,))
            if not title:
                raise ValueError(f"Title {title_id} not found")

            li = self.db.fetchone(
                conn, "SELECT * FROM library_items WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
            if require_ownership and not li:
                raise ValueError(f"Title {title_id} not found in your library")
            rr = self.db.fetchone(
                conn, "SELECT * FROM ratings_reviews WHERE user_id = ? AND title_id = ?", (uid, title_id)
            )
            genres = self.db.fetchall(
                conn,
                "SELECT g.id, g.name, g.color_hex FROM genres g JOIN title_genres tg ON tg.genre_id = g.id WHERE tg.title_id = ?",
                (title_id,),
            )
            credits = self.db.fetchall(
                conn,
                "SELECT p.id, p.name, tc.role_type, tc.character_name, tc.billing_order "
                "FROM people p JOIN title_credits tc ON tc.person_id = p.id WHERE tc.title_id = ? ORDER BY tc.billing_order ASC",
                (title_id,),
            )
            ext_ids = self.db.fetchall(
                conn, "SELECT provider, external_id, url FROM external_ids WHERE title_id = ?", (title_id,)
            )
            provenance = self.db.fetchall(
                conn,
                "SELECT provider, confidence, retrieved_at, conflicts_json FROM metadata_sources WHERE title_id = ? ORDER BY retrieved_at DESC",
                (title_id,),
            )

            seasons = self.db.fetchall(
                conn, "SELECT * FROM seasons WHERE title_id = ? ORDER BY season_number ASC", (title_id,)
            )
            for s in seasons:
                eps = self.db.fetchall(
                    conn,
                    """
                    SELECT e.*, COALESCE(wp.watched, 0) AS watched, COALESCE(wp.watch_count, 0) AS watch_count,
                           COALESCE(wp.repeat_count, 0) AS repeat_count, wp.last_watched_at, wp.notes AS user_notes
                    FROM episodes e
                    LEFT JOIN watch_progress wp ON wp.episode_id = e.id AND wp.user_id = ?
                    WHERE e.season_id = ?
                    ORDER BY e.episode_number ASC
                    """,
                    (uid, s["id"]),
                )
                for ep in eps:
                    ep["watched"] = bool(ep["watched"])
                s["episodes"] = eps
                s["watched_count"] = sum(1 for e in eps if e["watched"])

            events = self.db.fetchall(
                conn,
                "SELECT * FROM viewing_events WHERE user_id = ? AND title_id = ? ORDER BY started_at DESC",
                (uid, title_id),
            )
            sessions = self.db.fetchall(
                conn,
                "SELECT * FROM watch_sessions WHERE user_id = ? AND title_id = ? ORDER BY watched_at DESC",
                (uid, title_id),
            )
            rewatches = self.db.fetchall(
                conn,
                "SELECT * FROM rewatch_records WHERE user_id = ? AND title_id = ? ORDER BY rewatch_number DESC",
                (uid, title_id),
            )

        completed_title_events = [e for e in events if e["status"] == "completed" and e["scope_type"] == "title"]
        first_watched = min((e["completed_at"] or e["started_at"] for e in completed_title_events), default=None)
        last_watched = max((e["completed_at"] or e["started_at"] for e in completed_title_events), default=None)
        title_rewatch_count = max(0, len(completed_title_events) - 1)

        langs = json_loads_safe(title["languages_json"], [])
        has_real_release = bool(title["release_date"]) and not (
            str(title["release_date"]).endswith("-01-01")
            and not title["official_runtime_minutes"]
            and not title["poster_url"]
        )
        has_runtime = bool(title["official_runtime_minutes"]) or (title["media_type"] != "movie" and len(seasons) > 0)
        completeness_checks = [
            has_real_release,
            has_runtime,
            bool(title["poster_url"]),
            bool(title["original_language"] or langs),
            bool(title["overview"]),
            bool(ext_ids),
        ]
        metadata_completeness = round(sum(1 for ok in completeness_checks if ok) / len(completeness_checks), 2)
        raw_conf = float(title["source_confidence"] if title["source_confidence"] is not None else metadata_completeness)
        effective_confidence = round(min(raw_conf, metadata_completeness), 2) if metadata_completeness < 1.0 else round(raw_conf, 2)
        metadata_source = provenance[0]["provider"] if provenance else ("external_id" if ext_ids else "local_stub")

        return {
            "id": title["id"],
            "media_type": title["media_type"],
            "title": title["title"],
            "original_title": title["original_title"],
            "slug": title["slug"],
            "release_date": title["release_date"],
            "release_year": title["release_year"],
            "finale_date": title["finale_date"],
            "series_status": title["series_status"],
            "official_runtime_minutes": title["official_runtime_minutes"],
            "overview": title["overview"],
            "tagline": title["tagline"],
            "poster_url": title["poster_url"],
            "backdrop_url": title["backdrop_url"],
            "original_language": title["original_language"],
            "languages": langs,
            "countries": json_loads_safe(title["countries_json"], []),
            "production_companies": json_loads_safe(title["production_companies_json"], []),
            "budget": title["budget"],
            "box_office": title["box_office"],
            "awards": json_loads_safe(title["awards_json"], []),
            "themes": json_loads_safe(title["themes_json"], []),
            "storytelling_tags": json_loads_safe(title["storytelling_tags_json"], []),
            "external_rating": title["external_rating"],
            "source_confidence": effective_confidence,
            "metadata_completeness": metadata_completeness,
            "metadata_source": metadata_source,
            "metadata_last_updated": title.get("updated_at"),
            "manual_overrides": json_loads_safe(title["manual_overrides_json"], {}),
            "last_explicit_refresh_at": title["last_explicit_refresh_at"],
            "status": li["status"] if li else "untracked",
            "is_favorite": bool(li["is_favorite"]) if li else False,
            "in_watchlist": bool(li["in_watchlist"]) if li else False,
            "custom_notes": li["custom_notes"] if li else None,
            "user_rating": rr["rating"] if rr else None,
            "review_text": rr["review_text"] if rr else None,
            "private_notes": rr["private_notes"] if rr else None,
            "genres": genres,
            "credits": credits,
            "directors": [c["name"] for c in credits if c["role_type"] == "director"],
            "writers": [c["name"] for c in credits if c["role_type"] == "writer"],
            "cast": [c for c in credits if c["role_type"] == "cast"],
            "external_ids": {e["provider"]: e["external_id"] for e in ext_ids},
            "provenance": [
                {
                    "provider": p["provider"],
                    "confidence": p["confidence"],
                    "retrieved_at": p["retrieved_at"],
                    "conflicts": json_loads_safe(p["conflicts_json"], []),
                }
                for p in provenance
            ],
            "seasons": seasons,
            "viewing_summary": {
                "first_watched_date": first_watched,
                "most_recent_watched_date": last_watched,
                "total_completed_viewings": len(completed_title_events),
                "rewatch_count": title_rewatch_count,
                "total_sessions": len(sessions),
                "actual_viewing_minutes": sum(int(s.get("actual_minutes_watched") or 0) for s in sessions),
            },
            "viewing_events": events,
            "watch_sessions": sessions,
            "rewatch_records": rewatches,
        }

    # --- Custom Lists (adding to a list NEVER creates a rewatch) ---
    def create_custom_list(self, name: str, description: str | None = None, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            list_id = self.db.insert_returning_id(
                conn,
                "INSERT INTO custom_lists (user_id, name, description) VALUES (?, ?, ?)",
                (uid, name.strip(), description),
            )
            row = self.db.fetchone(conn, "SELECT * FROM custom_lists WHERE id = ?", (list_id,))
        return row or {}

    def list_custom_lists(self, user_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            lists = self.db.fetchall(conn, "SELECT * FROM custom_lists WHERE user_id = ? ORDER BY created_at DESC", (uid,))
            for lst in lists:
                items = self.db.fetchall(
                    conn,
                    """
                    SELECT t.id, t.title, t.media_type, t.release_year, t.poster_url, li.status
                    FROM custom_list_items cli
                    JOIN titles t ON t.id = cli.title_id
                    LEFT JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                    WHERE cli.list_id = ?
                    ORDER BY cli.position ASC, cli.added_at DESC
                    """,
                    (uid, lst["id"]),
                )
                lst["items"] = items
                lst["item_count"] = len(items)
        return lists

    def add_title_to_list(self, list_id: int, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            lst = self.db.fetchone(conn, "SELECT id FROM custom_lists WHERE id = ? AND user_id = ?", (list_id, uid))
            if not lst:
                raise ValueError("Custom list not found")
            self.db.execute(
                conn,
                "INSERT OR IGNORE INTO custom_list_items (list_id, title_id) VALUES (?, ?)",
                (list_id, title_id),
            )
        return {"list_id": list_id, "title_id": title_id, "added": True}
