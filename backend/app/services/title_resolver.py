"""TitleResolver: Canonical slugging, alias dictionary, normalized & phonetic matching, and user-library scoping."""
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


def normalize_title_text(text: str) -> str:
    """Normalize punctuation, ampersands, whitespace, and accents for title matching."""
    s = (text or "").strip().lower()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"\s*&\s*", " and ", s)
    s = re.sub(r"[^\w\s']", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _consonant_word(word: str) -> str:
    w = re.sub(r"[^a-z0-9]", "", word.lower())
    if not w:
        return ""
    w = w.replace("ph", "f").replace("ck", "k").replace("qu", "k").replace("q", "k").replace("c", "k").replace("z", "s")
    w = re.sub(r"(?<=[a-z])h", "", w)
    return w[0] + re.sub(r"[aeiouy]", "", w[1:])


# Common STT / alternate-title alias dictionary (normalized keys -> canonical normalized forms)
TITLE_ALIASES: dict[str, list[str]] = {
    "caption marvel": ["captain marvel"],
    "captian marvel": ["captain marvel"],
    "fast and furious": ["fast and furious", "the fast and the furious"],
    "the fast and the furious": ["fast and furious", "the fast and the furious"],
    "money heist": ["money heist", "la casa de papel"],
    "la casa de papel": ["money heist", "la casa de papel"],
    "iron man": ["iron man"],
    "ironman": ["iron man"],
    "breaking bad": ["breaking bad"],
    "interstellar": ["interstellar"],
    "inter stellar": ["interstellar"],
}


class TitleResolver:
    def __init__(self, db: DatabaseManager):
        self.db = db

    @classmethod
    def _expand_query_variants(cls, query: str) -> list[str]:
        norm = normalize_title_text(query)
        variants = [norm]
        if norm in TITLE_ALIASES:
            for alt in TITLE_ALIASES[norm]:
                if alt not in variants:
                    variants.append(alt)
        # Also apply word-level STT slip fixes
        if "caption " in norm:
            variants.append(norm.replace("caption ", "captain "))
        return variants

    @classmethod
    def score_title_match(cls, query: str, candidate_title: str, original_title: str | None = None) -> float:
        variants = cls._expand_query_variants(query)
        cand_norms = [normalize_title_text(candidate_title)]
        if original_title:
            cand_norms.append(normalize_title_text(original_title))
        # Also expand candidate aliases (e.g. Money Heist <-> La Casa de Papel)
        for cn in list(cand_norms):
            if cn in TITLE_ALIASES:
                cand_norms.extend(TITLE_ALIASES[cn])

        best = 0.0
        for qv in variants:
            for cv in cand_norms:
                if not qv or not cv:
                    continue
                if qv == cv:
                    return 1.0
                ratio = difflib.SequenceMatcher(None, qv, cv).ratio()
                # Token-level + phonetic boost when word counts match
                q_words = qv.split()
                c_words = cv.split()
                if len(q_words) == len(c_words) and q_words:
                    word_scores = []
                    for qw, cw in zip(q_words, c_words):
                        if qw == cw:
                            word_scores.append(1.0)
                        elif _consonant_word(qw) and _consonant_word(qw) == _consonant_word(cw):
                            word_scores.append(0.92)
                        else:
                            word_scores.append(difflib.SequenceMatcher(None, qw, cw).ratio())
                    token_avg = sum(word_scores) / len(word_scores)
                    ratio = max(ratio, token_avg)
                if qv in cv and len(qv) >= 4:
                    # Substring match (stronger if length is close, weaker for broad franchise words like "marvel")
                    len_ratio = len(qv) / max(len(cv), 1)
                    ratio = max(ratio, 0.72 + 0.22 * len_ratio)
                best = max(best, ratio)
        return round(min(1.0, best), 3)

    def find_local_matches(
        self,
        query: str,
        media_type: str | None = None,
        year: int | None = None,
        user_id: int | None = None,
        library_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Return ranked local candidate titles for a query string, optionally scoped to user's library."""
        with self.db.transaction() as conn:
            params: list[Any] = []
            if library_only:
                uid = user_id or self.db.get_default_user_id(conn)
                sql = (
                    "SELECT t.*, li.status AS library_status, li.id AS library_item_id "
                    "FROM titles t "
                    "JOIN library_items li ON li.title_id = t.id "
                    "WHERE li.user_id = ?"
                )
                params.append(uid)
                if media_type:
                    sql += " AND t.media_type = ?"
                    params.append(media_type)
            else:
                sql = "SELECT * FROM titles"
                if media_type:
                    sql += " WHERE media_type = ?"
                    params.append(media_type)
            rows = self.db.fetchall(conn, sql, tuple(params))

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            score = self.score_title_match(query, row["title"], row.get("original_title"))
            if year and row.get("release_year") == year:
                score = min(1.0, score + 0.08)
            if score >= 0.55:
                item = dict(row)
                item["match_confidence"] = round(score, 3)
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:15]]

    def resolve_single_local(
        self,
        query: str,
        media_type: str | None = None,
        year: int | None = None,
        user_id: int | None = None,
        library_only: bool = False,
    ) -> dict[str, Any]:
        """Resolve a query to either a unique title, ambiguous candidates, or not_found."""
        matches = self.find_local_matches(
            query,
            media_type=media_type,
            year=year,
            user_id=user_id,
            library_only=library_only,
        )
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
