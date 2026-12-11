"""ImportOrchestrator: One-Command Cinema Import + Bulk CSV/XLSX/JSON History Import."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe
from app.services.history_manager import HistoryManager
from app.services.library_manager import LibraryManager
from app.services.metadata_reconciler import MetadataReconciler
from app.services.metadata_researcher import MetadataResearcher
from app.services.title_resolver import TitleResolver


class ImportOrchestrator:
    def __init__(
        self,
        db: DatabaseManager,
        researcher: MetadataResearcher,
        reconciler: MetadataReconciler,
        library: LibraryManager,
        history: HistoryManager,
        resolver: TitleResolver,
    ):
        self.db = db
        self.researcher = researcher
        self.reconciler = reconciler
        self.library = library
        self.history = history
        self.resolver = resolver

    def one_command_import(
        self,
        query: str,
        media_type: str | None = None,
        selected_external_id: str | None = None,
        add_to_status: str = "plan_to_watch",
        in_watchlist: bool = False,
        preview_only: bool = False,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        local_matches = self.resolver.find_local_matches(query, media_type=media_type)
        exact_local = [m for m in local_matches if m["match_confidence"] >= 0.96]
        if exact_local and not selected_external_id:
            return {
                "status": "already_in_library",
                "title": self.library.get_title_detail(exact_local[0]["id"], user_id),
                "message": f"'{exact_local[0]['title']}' is already in your Cinephile OS library.",
            }

        tmdb_search = self.researcher.search_tmdb(query, media_type=media_type)
        if not tmdb_search["available"]:
            return {
                "status": "provider_unconfigured",
                "query": query,
                "provider_errors": {"tmdb": tmdb_search.get("error")},
                "message": (
                    "TMDB_API_KEY is not configured, so external metadata lookup could not run. "
                    "Configure TMDB_API_KEY in .env for automatic one-command metadata import, "
                    "or add the title manually via POST /api/library/titles."
                ),
                "can_create_manual_stub": True,
            }

        candidates = tmdb_search["results"]
        if not candidates and not selected_external_id:
            return {"status": "not_found", "query": query, "candidates": []}

        chosen = None
        if selected_external_id:
            chosen = next((c for c in candidates if c["external_id"] == selected_external_id), None)
            if not chosen:
                chosen = {"external_id": selected_external_id, "media_type": media_type or "movie"}
        elif len(candidates) > 1 and preview_only:
            return {"status": "preview_candidates", "query": query, "candidates": candidates}
        else:
            chosen = candidates[0]

        tmdb_detail = self.researcher.fetch_tmdb_details(chosen["external_id"], chosen["media_type"])
        primary_data = tmdb_detail.get("data")
        if not primary_data:
            # Automatic OMDb fallback when TMDB times out or drops connection
            omdb_fb = self.researcher.fetch_omdb_details(title=chosen.get("title") or query, year=chosen.get("release_year"))
            if omdb_fb.get("data"):
                primary_data = omdb_fb["data"]
                if not primary_data.get("poster_url") and chosen.get("poster_url"):
                    primary_data["poster_url"] = chosen["poster_url"]
            else:
                return {"status": "failed", "error": tmdb_detail.get("error") or omdb_fb.get("error") or "Metadata lookup timed out"}

        omdb_detail = self.researcher.fetch_omdb_details(
            title=primary_data["title"],
            year=primary_data.get("release_year"),
            imdb_id=(primary_data.get("external_ids") or {}).get("imdb"),
        )
        secondary_data = omdb_detail.get("data")
        reconciled = self.reconciler.reconcile(primary=primary_data, secondary=secondary_data)

        if preview_only:
            return {
                "status": "preview_ready",
                "merged": reconciled["merged"],
                "conflicts": reconciled["conflicts"],
                "missing_fields": reconciled["missing_fields"],
                "confidence": reconciled["confidence"],
                "sources": ["tmdb"] + (["omdb"] if secondary_data else []),
            }

        merged = reconciled["merged"]
        merged["status"] = add_to_status
        merged["in_watchlist"] = in_watchlist
        merged["source_confidence"] = reconciled["confidence"]

        created_res = self.library.create_title(merged, user_id=user_id)
        title_id = created_res["title"]["id"]

        with self.db.transaction() as conn:
            self.reconciler.record_provenance(
                conn, title_id, "tmdb", primary_data, tmdb_detail.get("confidence", 0.95), reconciled["conflicts"]
            )
            if secondary_data:
                self.reconciler.record_provenance(
                    conn, title_id, "omdb", secondary_data, omdb_detail.get("confidence", 0.85), reconciled["conflicts"]
                )

        return {
            "status": "imported" if created_res["created"] else "already_in_library",
            "title": self.library.get_title_detail(title_id, user_id),
            "import_report": {
                "sources_used": ["tmdb"] + (["omdb"] if secondary_data else []),
                "confidence": reconciled["confidence"],
                "conflicts": reconciled["conflicts"],
                "missing_fields": reconciled["missing_fields"],
                "note": "Imported title added as unwatched by default unless explicitly specified.",
            },
        }

    def _parse_rows(self, filename: str, raw_bytes: bytes) -> list[dict[str, Any]]:
        lower = filename.lower()
        if lower.endswith(".json"):
            data = json.loads(raw_bytes.decode("utf-8"))
            return data if isinstance(data, list) else data.get("items", [])
        if lower.endswith(".csv"):
            text = raw_bytes.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
            return [dict(row) for row in reader]
        if lower.endswith(".xlsx"):
            import openpyxl  # type: ignore

            wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True)
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(next(rows_iter, []))]
            parsed = []
            for r in rows_iter:
                if any(v is not None for v in r):
                    parsed.append({headers[i]: r[i] for i in range(min(len(headers), len(r)))})
            return parsed
        raise ValueError("Unsupported bulk import file format. Use CSV, XLSX, or JSON.")

    def preview_bulk_history(self, filename: str, raw_bytes: bytes, user_id: int | None = None) -> dict[str, Any]:
        rows = self._parse_rows(filename, raw_bytes)
        preview_items = []
        dup_count = 0
        ambiguous_count = 0
        error_count = 0

        for idx, row in enumerate(rows):
            norm = {k.strip().lower(): v for k, v in row.items() if k}
            title_name = str(norm.get("title") or norm.get("name") or "").strip()
            if not title_name:
                error_count += 1
                preview_items.append({"row_index": idx, "status": "error", "error": "Missing title column", "raw": row})
                continue

            media_type = str(norm.get("media_type") or norm.get("type") or "movie").strip().lower()
            if media_type not in ("movie", "series", "anime"):
                media_type = "movie"
            year_raw = norm.get("year") or norm.get("release_year")
            year = int(str(year_raw)[:4]) if year_raw and str(year_raw)[:4].isdigit() else None
            watched_at = str(norm.get("watched_at") or norm.get("date") or datetime.now(timezone.utc).date().isoformat())
            mins_raw = norm.get("actual_minutes_watched") or norm.get("minutes") or norm.get("runtime")
            minutes = int(float(mins_raw)) if mins_raw not in (None, "") else None
            rating_raw = norm.get("rating")
            rating = float(rating_raw) if rating_raw not in (None, "") else None
            notes = str(norm.get("notes") or "") or None

            res = self.resolver.resolve_single_local(title_name, media_type=media_type, year=year)
            item_status = "ready_new_title"
            matched_title_id = None
            candidates = []

            if res["status"] == "resolved":
                matched_title_id = res["title"]["id"]
                existing_hist = self.history.list_history(title_id=matched_title_id, user_id=user_id)
                if any(h["watched_at"][:10] == watched_at[:10] for h in existing_hist):
                    item_status = "duplicate_session"
                    dup_count += 1
                else:
                    item_status = "ready_existing_title"
            elif res["status"] == "ambiguous":
                item_status = "ambiguous"
                ambiguous_count += 1
                candidates = [{"id": c["id"], "title": c["title"], "release_year": c.get("release_year")} for c in res["candidates"]]

            preview_items.append(
                {
                    "row_index": idx,
                    "status": item_status,
                    "title": title_name,
                    "media_type": media_type,
                    "release_year": year,
                    "watched_at": watched_at,
                    "actual_minutes_watched": minutes,
                    "rating": rating,
                    "notes": notes,
                    "matched_title_id": matched_title_id,
                    "candidates": candidates,
                }
            )

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            cur = self.db.execute(
                conn,
                """
                INSERT INTO import_jobs (
                    user_id, job_type, status, source_filename, total_items,
                    skipped_duplicates, ambiguous_items, error_count, preview_json
                ) VALUES (?, 'bulk_history', 'preview', ?, ?, ?, ?, ?, ?)
                """,
                (uid, filename, len(rows), dup_count, ambiguous_count, error_count, json.dumps(preview_items)),
            )
            job_id = int(cur.lastrowid)

        return {
            "job_id": job_id,
            "status": "preview",
            "filename": filename,
            "total_items": len(rows),
            "duplicate_count": dup_count,
            "ambiguous_count": ambiguous_count,
            "error_count": error_count,
            "items": preview_items,
        }

    def commit_bulk_history(
        self, job_id: int, resolutions: dict[str, Any] | None = None, skip_duplicates: bool = True, user_id: int | None = None
    ) -> dict[str, Any]:
        resolutions = resolutions or {}
        with self.db.transaction() as conn:
            job = self.db.fetchone(conn, "SELECT * FROM import_jobs WHERE id = ?", (job_id,))
            if not job:
                raise ValueError(f"Import job {job_id} not found")
            items = json_loads_safe(job["preview_json"], [])

        imported = 0
        skipped = 0
        errors: list[dict[str, Any]] = []

        for item in items:
            idx_key = str(item["row_index"])
            st = item["status"]
            if st == "error":
                errors.append(item)
                continue
            if st == "duplicate_session" and skip_duplicates:
                skipped += 1
                continue

            title_id = item.get("matched_title_id")
            if st == "ambiguous":
                resolved_id = resolutions.get(idx_key)
                if not resolved_id:
                    skipped += 1
                    continue
                title_id = int(resolved_id)

            if not title_id:
                created = self.library.create_title(
                    {
                        "media_type": item["media_type"],
                        "title": item["title"],
                        "release_year": item.get("release_year"),
                        "official_runtime_minutes": item.get("actual_minutes_watched"),
                        "status": "watched",
                    },
                    user_id=user_id,
                )
                title_id = created["title"]["id"]

            sess_res = self.history.record_session(
                title_id=title_id,
                watched_at=item["watched_at"],
                actual_minutes_watched=item.get("actual_minutes_watched"),
                is_historical_import=True,
                complete_event=True,
                notes=item.get("notes"),
                source="bulk_import",
                user_id=user_id,
            )
            if sess_res.get("status") == "duplicate_skipped":
                skipped += 1
            else:
                imported += 1
                if item.get("rating") is not None:
                    self.library.set_rating_review(title_id, item["rating"], None, None, user_id=user_id)

        report = {"imported": imported, "skipped_duplicates": skipped, "errors": errors}
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                """
                UPDATE import_jobs
                SET status = 'completed', processed_items = total_items, imported_items = ?,
                    skipped_duplicates = ?, error_count = ?, report_json = ?, completed_at = datetime('now')
                WHERE id = ?
                """,
                (imported, skipped, len(errors), json.dumps(report), job_id),
            )
        return {"job_id": job_id, "status": "completed", **report}
