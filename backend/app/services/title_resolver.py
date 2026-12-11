"""TitleResolver: Canonical slugging, fuzzy matching, and ambiguous title disambiguation."""
from __future__ import annotations

import difflib
import re
from typing import Any

from app.db.database import DatabaseManager


def slugify(text: str, year: int | None = None) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not base:
        base = "title"
    return f"{base}-{year}" if year else base


class TitleResolver:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def find_local_matches(
        self, query: str, media_type: str | None = None, year: int | None = None
    ) -> list[dict[str, Any]]:
        """Return ranked local candidate titles for a query string."""
        q_norm = query.strip().lower()
        with self.db.transaction() as conn:
            sql = "SELECT * FROM titles"
            params: list[Any] = []
            if media_type:
                sql += " WHERE media_type = ?"
                params.append(media_type)
            rows = self.db.fetchall(conn, sql, tuple(params))

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            t_low = row["title"].lower()
            orig_low = (row.get("original_title") or "").lower()
            score = max(
                difflib.SequenceMatcher(None, q_norm, t_low).ratio(),
                difflib.SequenceMatcher(None, q_norm, orig_low).ratio() if orig_low else 0.0,
            )
            if q_norm == t_low or (orig_low and q_norm == orig_low):
                score = 1.0
            elif q_norm in t_low:
                score = max(score, 0.86)
            if year and row.get("release_year") == year:
                score = min(1.0, score + 0.08)
            if score >= 0.55:
                item = dict(row)
                item["match_confidence"] = round(score, 3)
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:10]]

    def resolve_single_local(
        self, query: str, media_type: str | None = None, year: int | None = None
    ) -> dict[str, Any]:
        """Resolve a query to either a unique title, ambiguous candidates, or not_found."""
        matches = self.find_local_matches(query, media_type=media_type, year=year)
        if not matches:
            return {"status": "not_found", "title": None, "candidates": []}
        top = matches[0]
        if top["match_confidence"] >= 0.92:
            ties = [m for m in matches[1:] if m["match_confidence"] >= 0.92]
            if not ties:
                return {"status": "resolved", "title": top, "candidates": [top]}
        if len(matches) == 1 and top["match_confidence"] >= 0.72:
            return {"status": "resolved", "title": top, "candidates": [top]}
        return {"status": "ambiguous", "title": None, "candidates": matches[:5]}
