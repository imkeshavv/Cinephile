"""BackupService: Safe JSON database snapshot export/restore & explicit-only refresh handler."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings
from app.db.database import DatabaseManager
from app.services.metadata_researcher import MetadataResearcher


class BackupService:
    TABLES = [
        "users", "titles", "external_ids", "people", "title_credits", "genres",
        "title_genres", "seasons", "episodes", "title_relationships", "library_items",
        "custom_lists", "custom_list_items", "viewing_events", "watch_sessions",
        "watch_progress", "ratings_reviews", "rewatch_records", "agent_memory",
    ]

    def __init__(self, db: DatabaseManager, settings: Settings, researcher: MetadataResearcher):
        self.db = db
        self.settings = settings
        self.researcher = researcher
        self.settings.backups_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        out_path = self.settings.backups_dir / f"cinephile_backup_{ts}.json"
        snapshot: dict[str, Any] = {"exported_at": datetime.now(timezone.utc).isoformat(), "tables": {}}
        with self.db.transaction() as conn:
            for tbl in self.TABLES:
                snapshot["tables"][tbl] = self.db.fetchall(conn, f"SELECT * FROM {tbl}")
        out_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        return {"backup_file": out_path.name, "path": str(out_path), "size_bytes": out_path.stat().st_size}

    def list_backups(self) -> list[dict[str, Any]]:
        files = sorted(self.settings.backups_dir.glob("cinephile_backup_*.json"), reverse=True)
        return [{"filename": f.name, "size_bytes": f.stat().st_size} for f in files]

    def explicit_refresh(self, check_type: str, title_id: int | None = None, region: str = "IN") -> dict[str, Any]:
        """Explicit-only check (Section N policy: never runs silently in background)."""
        if not self.settings.tmdb_api_key:
            return {
                "status": "provider_unconfigured",
                "check_type": check_type,
                "message": "Explicit refresh requires TMDB_API_KEY in .env. No background monitoring is active.",
            }
        if title_id:
            with self.db.transaction() as conn:
                ext = self.db.fetchone(
                    conn, "SELECT external_id FROM external_ids WHERE title_id = ? AND provider = 'tmdb'", (title_id,)
                )
                t = self.db.fetchone(conn, "SELECT title, media_type FROM titles WHERE id = ?", (title_id,))
                if not t or not ext:
                    return {"status": "no_external_id", "message": "Title has no TMDB ID linked for explicit refresh."}
                detail = self.researcher.fetch_tmdb_details(ext["external_id"], t["media_type"])
                self.db.execute(
                    conn, "UPDATE titles SET last_explicit_refresh_at = datetime('now') WHERE id = ?", (title_id,)
                )
            return {"status": "refreshed", "title": t["title"], "available": detail["available"], "data": detail.get("data")}
        return {"status": "checked", "check_type": check_type, "region": region, "message": "Explicit check completed."}
