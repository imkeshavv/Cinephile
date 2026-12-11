"""RelationshipEngine: Franchise, sequel/prequel, spin-off, remake, reboot & universe graph."""
from __future__ import annotations

from typing import Any

from app.db.database import DatabaseManager


class RelationshipEngine:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def add_relationship(
        self,
        source_title_id: int,
        target_title_id: int,
        relationship_type: str,
        franchise_name: str | None = None,
        release_order: int | None = None,
        chronological_order: int | None = None,
        franchise_order: int | None = None,
        provenance: str = "manual",
        confidence: float = 1.0,
    ) -> dict[str, Any]:
        if source_title_id == target_title_id:
            raise ValueError("A title cannot have a relationship with itself.")
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                """
                INSERT OR REPLACE INTO title_relationships
                (source_title_id, target_title_id, relationship_type, franchise_name,
                 release_order, chronological_order, franchise_order, provenance, confidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_title_id,
                    target_title_id,
                    relationship_type,
                    franchise_name,
                    release_order,
                    chronological_order,
                    franchise_order,
                    provenance,
                    confidence,
                ),
            )
            row = self.db.fetchone(
                conn,
                "SELECT * FROM title_relationships WHERE source_title_id = ? AND target_title_id = ? AND relationship_type = ?",
                (source_title_id, target_title_id, relationship_type),
            )
        return row or {}

    def get_title_relationships(self, title_id: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            outgoing = self.db.fetchall(
                conn,
                """
                SELECT r.*, t.title AS related_title, t.media_type AS related_media_type,
                       t.release_year AS related_year, t.poster_url AS related_poster_url,
                       t.official_runtime_minutes AS related_runtime,
                       COALESCE(li.status, 'untracked') AS watch_status
                FROM title_relationships r
                JOIN titles t ON t.id = r.target_title_id
                LEFT JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                WHERE r.source_title_id = ?
                ORDER BY COALESCE(r.franchise_order, r.release_order, t.release_year, 9999)
                """,
                (uid, title_id),
            )
            incoming = self.db.fetchall(
                conn,
                """
                SELECT r.*, t.title AS related_title, t.media_type AS related_media_type,
                       t.release_year AS related_year, t.poster_url AS related_poster_url,
                       t.official_runtime_minutes AS related_runtime,
                       COALESCE(li.status, 'untracked') AS watch_status
                FROM title_relationships r
                JOIN titles t ON t.id = r.source_title_id
                LEFT JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                WHERE r.target_title_id = ?
                ORDER BY COALESCE(r.franchise_order, r.release_order, t.release_year, 9999)
                """,
                (uid, title_id),
            )
        return {"title_id": title_id, "outgoing": outgoing, "incoming": incoming}

    def list_franchises(self, order_by: str = "release", user_id: int | None = None) -> list[dict[str, Any]]:
        """Group connected titles by franchise_name with release, chronological, or franchise ordering."""
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            rels = self.db.fetchall(
                conn,
                """
                SELECT r.*,
                       s.title AS source_title, s.release_year AS source_year, s.media_type AS source_type,
                       s.poster_url AS source_poster, s.official_runtime_minutes AS source_runtime,
                       COALESCE(ls.status, 'untracked') AS source_status,
                       t.title AS target_title, t.release_year AS target_year, t.media_type AS target_type,
                       t.poster_url AS target_poster, t.official_runtime_minutes AS target_runtime,
                       COALESCE(lt.status, 'untracked') AS target_status
                FROM title_relationships r
                JOIN titles s ON s.id = r.source_title_id
                JOIN titles t ON t.id = r.target_title_id
                LEFT JOIN library_items ls ON ls.title_id = s.id AND ls.user_id = ?
                LEFT JOIN library_items lt ON lt.title_id = t.id AND lt.user_id = ?
                """,
                (uid, uid),
            )

        grouped: dict[str, dict[str, Any]] = {}
        for r in rels:
            fname = r.get("franchise_name") or f"{r['source_title']} Universe"
            bucket = grouped.setdefault(fname, {"franchise_name": fname, "nodes": {}, "edges": []})
            bucket["nodes"][r["source_title_id"]] = {
                "title_id": r["source_title_id"],
                "title": r["source_title"],
                "media_type": r["source_type"],
                "release_year": r["source_year"],
                "poster_url": r["source_poster"],
                "official_runtime_minutes": r["source_runtime"],
                "watch_status": r["source_status"],
                "release_order": r.get("release_order") or r["source_year"] or 9999,
                "chronological_order": r.get("chronological_order") or r["source_year"] or 9999,
                "franchise_order": r.get("franchise_order") or 1,
            }
            bucket["nodes"][r["target_title_id"]] = {
                "title_id": r["target_title_id"],
                "title": r["target_title"],
                "media_type": r["target_type"],
                "release_year": r["target_year"],
                "poster_url": r["target_poster"],
                "official_runtime_minutes": r["target_runtime"],
                "watch_status": r["target_status"],
                "release_order": (r.get("release_order") or r["target_year"] or 9999),
                "chronological_order": (r.get("chronological_order") or r["target_year"] or 9999),
                "franchise_order": (r.get("franchise_order") or 2),
            }
            bucket["edges"].append(
                {
                    "source_title_id": r["source_title_id"],
                    "target_title_id": r["target_title_id"],
                    "relationship_type": r["relationship_type"],
                    "provenance": r["provenance"],
                    "confidence": r["confidence"],
                }
            )

        sort_key_map = {
            "release": lambda n: (n["release_year"] or 9999, n["release_order"]),
            "chronological": lambda n: (n["chronological_order"], n["release_year"] or 9999),
            "franchise": lambda n: (n["franchise_order"], n["release_year"] or 9999),
        }
        key_fn = sort_key_map.get(order_by, sort_key_map["release"])

        franchises = []
        for fname, data in sorted(grouped.items()):
            items = sorted(data["nodes"].values(), key=key_fn)
            watched_count = sum(1 for i in items if i["watch_status"] == "watched")
            known_runtime = sum(i["official_runtime_minutes"] for i in items if i["official_runtime_minutes"])
            unknown_count = sum(1 for i in items if not i["official_runtime_minutes"])
            franchises.append(
                {
                    "franchise_name": fname,
                    "total_titles": len(items),
                    "watched_titles": watched_count,
                    "completion_percentage": round((watched_count / len(items)) * 100, 1) if items else 0.0,
                    "known_official_runtime_minutes": known_runtime,
                    "unknown_runtime_titles": unknown_count,
                    "items": items,
                    "edges": data["edges"],
                }
            )
        return franchises
