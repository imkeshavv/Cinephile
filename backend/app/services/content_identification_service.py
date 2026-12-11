"""ContentIdentificationService: Dedicated TMDB Movie vs TV Series identification with TTL caching."""
from __future__ import annotations

import time
from typing import Any

from app.services.metadata_researcher import MetadataResearcher
from app.services.title_resolution_service import TitleResolutionService


class ContentIdentificationService:
    """Identifies whether a title is a movie or TV series using TMDB before ever asking Boss."""

    def __init__(self, researcher: MetadataResearcher, cache_ttl_seconds: int = 900, provider_svc: Any | None = None):
        self.researcher = researcher
        self.provider_svc = provider_svc
        self.cache_ttl = cache_ttl_seconds
        self._search_cache: dict[tuple[str, str | None], tuple[float, dict[str, Any]]] = {}

    def _cached_search(self, query: str, media_type: str | None) -> dict[str, Any]:
        key = (query.strip().lower(), media_type)
        now = time.monotonic()
        cached = self._search_cache.get(key)
        if cached and (now - cached[0]) < self.cache_ttl:
            return cached[1]
        if self.provider_svc is not None:
            res = self.provider_svc.search_all_providers(query, media_type=media_type)
        else:
            res = self.researcher.search_tmdb(query, media_type=media_type)
        if res.get("available"):
            self._search_cache[key] = (now, res)
        return res

    def identify(
        self,
        query: str,
        preferred_media_type: str | None = None,
        year: int | None = None,
    ) -> dict[str, Any]:
        """Search both movie and TV endpoints on TMDB and classify unambiguously when possible."""
        q_clean = query.strip()
        if not q_clean:
            return {"status": "not_found", "query": q_clean, "candidates": []}

        if preferred_media_type in ("movie", "series", "anime"):
            res = self._cached_search(q_clean, preferred_media_type)
            if not res.get("available"):
                return {"status": "provider_unavailable", "query": q_clean, "error": res.get("error"), "candidates": []}
            cands = self._rank_candidates(q_clean, res.get("results", []), year=year)
            if not cands:
                return {"status": "not_found", "query": q_clean, "candidates": []}
            if len(cands) > 1 and self._has_close_tie(cands, q_clean):
                return {"status": "ambiguous_candidates", "query": q_clean, "candidates": cands[:4]}
            return {"status": "identified", "media_type": cands[0]["media_type"], "selected": cands[0], "candidates": cands[:4]}

        # Search BOTH movie and TV databases on TMDB
        movie_res = self._cached_search(q_clean, "movie")
        tv_res = self._cached_search(q_clean, "series")

        if not movie_res.get("available") and not tv_res.get("available"):
            return {
                "status": "provider_unavailable",
                "query": q_clean,
                "error": movie_res.get("error") or tv_res.get("error"),
                "candidates": [],
            }

        movies = self._rank_candidates(q_clean, movie_res.get("results", []), year=year)
        series = self._rank_candidates(q_clean, tv_res.get("results", []), year=year)

        if not movies and not series:
            return {"status": "not_found", "query": q_clean, "candidates": []}

        top_m = movies[0] if movies else None
        top_s = series[0] if series else None

        # Check if BOTH a movie and a series are strong matches for the title
        if top_m and top_s:
            m_sim = top_m["match_confidence"]
            s_sim = top_s["match_confidence"]
            if m_sim >= 0.85 and s_sim >= 0.85 and abs(m_sim - s_sim) < 0.12:
                return {
                    "status": "ambiguous_type",
                    "query": q_clean,
                    "movie_candidate": top_m,
                    "series_candidate": top_s,
                    "candidates": [top_m, top_s],
                }
            chosen_list = movies if m_sim >= s_sim else series
        else:
            chosen_list = movies or series

        # Check if multiple movies (or series) share the exact same name
        if len(chosen_list) > 1 and self._has_close_tie(chosen_list, q_clean):
            return {"status": "ambiguous_candidates", "query": q_clean, "candidates": chosen_list[:4]}

        best = chosen_list[0]
        return {
            "status": "identified",
            "media_type": best["media_type"],
            "selected": best,
            "candidates": chosen_list[:4],
        }

    @staticmethod
    def _normalize_for_match(text: str) -> str:
        s = text.strip().lower().replace("&", " and ")
        s = " ".join(s.split())
        if s.startswith("the "):
            s = s[4:]
        return s

    @classmethod
    def _rank_candidates(cls, query: str, raw: list[dict[str, Any]], year: int | None = None) -> list[dict[str, Any]]:
        q_norm = cls._normalize_for_match(query)
        ranked: list[dict[str, Any]] = []
        for item in raw:
            title_str = item.get("title") or ""
            orig_str = item.get("original_title") or ""
            sim = max(
                TitleResolutionService.similarity(query, title_str, orig_str),
                TitleResolutionService.similarity(q_norm, cls._normalize_for_match(title_str), cls._normalize_for_match(orig_str)),
            )
            if year and item.get("release_year") == year:
                sim = min(1.0, sim + 0.08)
            if sim >= 0.65:
                votes = int(item.get("vote_count") or 0)
                pop = float(item.get("popularity") or 0.0)
                # Relevance boost prevents obscure 1939 films from beating modern blockbusters like Fast & Furious (2001)
                pop_bonus = min(0.18, (votes / 4000.0) * 0.14 + (pop / 100.0) * 0.04)
                ry = item.get("release_year") or 0
                if not year and ry and ry < 1970 and votes < 250:
                    pop_bonus -= 0.15
                rank_score = round(sim + pop_bonus, 4)
                ranked.append({**item, "match_confidence": round(sim, 3), "rank_score": rank_score})
        ranked.sort(key=lambda x: (x["rank_score"], 1 if x.get("poster_url") else 0), reverse=True)
        return ranked

    @staticmethod
    def _has_close_tie(candidates: list[dict[str, Any]], query: str) -> bool:
        if len(candidates) < 2:
            return False
        q = query.strip().lower()
        first, second = candidates[0], candidates[1]
        first_exact = (first.get("title") or "").strip().lower() == q
        second_exact = (second.get("title") or "").strip().lower() == q
        if first_exact and second_exact and first.get("release_year") != second.get("release_year"):
            return True
        return False
