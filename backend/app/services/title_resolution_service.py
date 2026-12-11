"""TitleResolutionService: Title extraction, fuzzy/phonetic matching, DB + external search."""
from __future__ import annotations

import difflib
import re
from typing import Any

from app.services.metadata_researcher import MetadataResearcher
from app.services.title_resolver import TitleResolver


def _phonetic_skeleton(text: str) -> str:
    """Reduce repeated letters and vowels slightly to catch STT slips like Primmer -> Primer."""
    s = re.sub(r"[^a-z0-9]", "", text.lower())
    s = re.sub(r"(.)\1+", r"\1", s)
    return s


def _consonant_skeleton(text: str) -> str:
    """Aggressive phonetic consonant skeleton (e.g. 'damer' -> 'dmr', 'dahmer' -> 'dmr')."""
    s = re.sub(r"[^a-z0-9]", "", text.lower())
    if not s:
        return ""
    s = s.replace("ph", "f").replace("ck", "k").replace("qu", "k").replace("q", "k").replace("c", "k").replace("z", "s")
    # Drop silent h after consonants (except ch/sh/th) or before consonants/vowels inside words
    s = re.sub(r"(?<=[a-z])h", "", s)
    first = s[0]
    rest = re.sub(r"[aeiouy]", "", s[1:])
    combined = re.sub(r"(.)\1+", r"\1", first + rest)
    return combined


class TitleResolutionService:
    """Extracts intended movie/series titles from speech/text and resolves fuzzy matches."""

    FILLER_PREFIXES = (
        r"yo\s+orbit",
        r"hey\s+orbit",
        r"orbit",
        r"please",
        r"can\s+you",
        r"could\s+you",
    )

    def __init__(self, resolver: TitleResolver, researcher: MetadataResearcher, provider_svc: Any | None = None):
        self.resolver = resolver
        self.researcher = researcher
        self.provider_svc = provider_svc

    def _search_external(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        if self.provider_svc is not None:
            return self.provider_svc.search_all_providers(query, media_type=media_type)
        return self.researcher.search_tmdb(query, media_type=media_type)

    @classmethod
    def extract_title(cls, text: str) -> tuple[str, int | None]:
        """Extract clean title and optional release year from natural speech."""
        cleaned = text.strip()
        for p in cls.FILLER_PREFIXES:
            cleaned = re.sub(rf"^(?:{p})[,:\s]+", "", cleaned, flags=re.I)

        year = None
        ym = re.search(r"\b(19\d{2}|20\d{2})\b", cleaned)
        if ym:
            year = int(ym.group(1))

        # Remove leading command verbs
        cleaned = re.sub(
            r"^(?:add|import|search|find|mark|move|put|watch|watched|rewatch|i\s+watched|i\s+rewatched)\s+",
            "",
            cleaned,
            flags=re.I,
        )
        # Remove trailing destination / Hindi-Hinglish suffixes
        cleaned = re.sub(
            r"\s+(?:to|in|into|as|on|from)\s+(?:my\s+)?(?:movie\s+|series\s+|tv\s+)?(?:watchlist|pending|watched|rewatch|library|history).*$",
            "",
            cleaned,
            flags=re.I,
        )
        cleaned = re.sub(r"\s+(?:ko|mein|me)\s+(?:watchlist|pending|watched|add).*$", "", cleaned, flags=re.I)
        cleaned = re.sub(r"^(?:the\s+movie|the\s+series|the\s+show|movie|series|tv\s+show|web\s+series|anime)\s+", "", cleaned, flags=re.I)
        cleaned = cleaned.strip(" .,!?\"'")
        return cleaned, year

    @staticmethod
    def similarity(query: str, candidate: str, original_title: str | None = None) -> float:
        q = query.strip().lower()
        c = candidate.strip().lower()
        if not q or not c:
            return 0.0
        if q == c or (original_title and q == original_title.strip().lower()):
            return 1.0
        seq = difflib.SequenceMatcher(None, q, c).ratio()
        if original_title:
            seq = max(seq, difflib.SequenceMatcher(None, q, original_title.strip().lower()).ratio())
        skel_q = _phonetic_skeleton(q)
        skel_c = _phonetic_skeleton(c)
        skel_score = difflib.SequenceMatcher(None, skel_q, skel_c).ratio() if skel_q and skel_c else 0.0
        if skel_q == skel_c:
            skel_score = max(skel_score, 0.94)

        # Token / sub-phrase phonetic matching (handles STT hearing only part of a title, e.g. 'damer' -> 'Jeffrey Dahmer')
        tok_best = 0.0
        q_tokens = [t for t in re.split(r"[^a-z0-9]+", q) if len(t) >= 2]
        cand_sources = [c] + ([original_title.strip().lower()] if original_title else [])
        cons_q = _consonant_skeleton(q)
        for src in cand_sources:
            c_tokens = [t for t in re.split(r"[^a-z0-9]+", src) if len(t) >= 2]
            if len(c_tokens) > 1 or (q_tokens and len(q_tokens) < len(c_tokens)):
                windows = list(c_tokens)
                if len(q_tokens) >= 2:
                    for i in range(len(c_tokens) - len(q_tokens) + 1):
                        windows.append(" ".join(c_tokens[i : i + len(q_tokens)]))
                for w in windows:
                    w_seq = difflib.SequenceMatcher(None, q, w).ratio()
                    w_phon = difflib.SequenceMatcher(None, skel_q, _phonetic_skeleton(w)).ratio() if skel_q else 0.0
                    cons_w = _consonant_skeleton(w)
                    w_cons = difflib.SequenceMatcher(None, cons_q, cons_w).ratio() if cons_q and cons_w else 0.0
                    if cons_q and cons_q == cons_w and len(q) >= 3:
                        w_cons = max(w_cons, 0.92)
                    tok_best = max(tok_best, max(w_seq, w_phon, w_cons) * 0.92)

        return round(max(seq, skel_score, tok_best), 3)

    def resolve_title_spelling(
        self,
        raw_query: str,
        media_type: str | None = None,
        year: int | None = None,
    ) -> dict[str, Any]:
        """Resolve possible STT misspellings (e.g. 'Primmer' -> 'Primer') via local DB + TMDB."""
        query = raw_query.strip()
        if not query:
            return {"status": "empty", "query": query, "resolved_title": None, "candidates": []}

        # 1. Check local DB fuzzy matches first
        local = self.resolver.find_local_matches(query, media_type=media_type, year=year)
        if local and local[0]["match_confidence"] >= 0.88:
            top = local[0]
            return {
                "status": "resolved",
                "source": "local",
                "query": query,
                "resolved_title": top["title"],
                "corrected": top["title"].lower() != query.lower(),
                "confidence": top["match_confidence"],
                "candidates": local[:3],
            }

        # 2. Check external metadata providers (TMDB / iTunes / TVmaze / OMDb / Wikipedia)
        tmdb_res = self._search_external(query, media_type=media_type)
        if not tmdb_res.get("available"):
            if local:
                return {
                    "status": "needs_clarification",
                    "source": "local",
                    "query": query,
                    "resolved_title": local[0]["title"],
                    "candidates": local[:3],
                }
            return {
                "status": "provider_unavailable",
                "query": query,
                "error": tmdb_res.get("error"),
                "candidates": [],
            }

        results = list(tmdb_res.get("results", []))
        if not results:
            # Try simplified phonetic query (remove doubled letters: Primmer -> Primer)
            simplified = re.sub(r"([a-z])\1+", r"\1", query, flags=re.I)
            if simplified.lower() != query.lower():
                retry = self._search_external(simplified, media_type=media_type)
                results = list(retry.get("results", []))
        # If full phrase returned nothing (e.g. STT misheard one word in "the Jeffrey damage story"),
        # search internet providers with distinctive sub-queries/keywords and re-score against full query!
        if not results:
            stopwords = {
                "the", "a", "an", "of", "and", "or", "in", "on", "to", "for", "with", "by", "is",
                "movie", "film", "series", "show", "story", "part", "season", "episode", "chapter",
            }
            words = [w for w in re.findall(r"[a-zA-Z0-9]+", query) if len(w) >= 3]
            distinct = [w for w in words if w.lower() not in stopwords]
            subqueries: list[str] = []
            if len(distinct) >= 2:
                # Try longest/first distinctive words individually (max 2) and a 2-word pair if 3+ words
                if len(distinct) >= 3:
                    subqueries.append(f"{distinct[0]} {distinct[1]}")
                for w in sorted(distinct, key=len, reverse=True)[:2]:
                    if w not in subqueries:
                        subqueries.append(w)
            elif distinct and distinct[0].lower() != query.lower():
                subqueries.append(distinct[0])
            for sub_q in subqueries[:3]:
                sub_res = self._search_external(sub_q, media_type=media_type)
                if sub_res.get("available") and sub_res.get("results"):
                    results.extend(sub_res["results"])
        if not results and self.provider_svc is not None:
            wiki = self.provider_svc.search_wikipedia(query, media_type=media_type)
            if wiki.get("available"):
                results = list(wiki.get("results", []))

        scored: list[tuple[float, dict[str, Any]]] = []
        seen_keys: set[tuple[str, Any, str]] = set()
        for item in results:
            key = ((item.get("title") or "").strip().lower(), item.get("release_year"), item.get("media_type") or "")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            sim = self.similarity(query, item.get("title") or "", item.get("original_title"))
            if year and item.get("release_year") == year:
                sim = min(1.0, sim + 0.06)
            scored.append((sim, {**item, "match_confidence": sim}))
        scored.sort(key=lambda x: (x[0], float(x[1].get("popularity") or 0.0)), reverse=True)

        if not scored:
            return {"status": "not_found", "query": query, "resolved_title": None, "candidates": []}

        best_score, best_item = scored[0]
        exact_match = (best_item.get("title") or "").strip().lower() == query.lower()
        if exact_match or best_score >= 0.88:
            return {
                "status": "resolved",
                "source": best_item.get("provider") or "tmdb",
                "query": query,
                "resolved_title": best_item["title"],
                "corrected": not exact_match,
                "confidence": best_score,
                "candidates": [c for _, c in scored[:5]],
            }

        if best_score >= 0.48:
            return {
                "status": "needs_clarification",
                "source": best_item.get("provider") or "tmdb",
                "query": query,
                "resolved_title": best_item["title"],
                "confidence": best_score,
                "candidates": [c for _, c in scored[:4]],
            }

        return {"status": "not_found", "query": query, "resolved_title": None, "candidates": []}
