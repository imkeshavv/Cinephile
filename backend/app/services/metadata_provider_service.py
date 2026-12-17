"""MetadataProviderService: Multi-provider orchestration (TMDB, iTunes, TVmaze, OMDb, Wikipedia/Wikidata)."""
from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings
from app.services.metadata_researcher import MetadataResearcher

logger = logging.getLogger("orbit.metadata")

TVMAZE_BASE = "https://api.tvmaze.com"
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
IMDB_SUGGEST_URL = "https://v2.sg.media-imdb.com/suggestion"
JIKAN_ANIME_URL = "https://api.jikan.moe/v4/anime"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary"


class MetadataProviderService:
    """Zero-key + API-key multi-provider metadata search & details with TTL caching."""

    def __init__(self, settings: Settings, researcher: MetadataResearcher, cache_ttl: int = 900):
        self.settings = settings
        self.researcher = researcher
        self.cache_ttl = cache_ttl
        self._cache: dict[tuple[str, str], tuple[float, Any]] = {}

    def _get_cached(self, provider: str, key: str) -> Any | None:
        hit = self._cache.get((provider, key.lower()))
        if hit and (time.monotonic() - hit[0]) < self.cache_ttl:
            return hit[1]
        return None

    def _set_cached(self, provider: str, key: str, value: Any) -> None:
        self._cache[(provider, key.lower())] = (time.monotonic(), value)

    def search_itunes(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        """100% free, no-key Apple iTunes Search API for movies and TV shows."""
        cache_key = f"{media_type or 'all'}:{query}"
        cached = self._get_cached("itunes_search", cache_key)
        if cached is not None:
            return cached
        entity = "movie" if media_type == "movie" else ("tvSeason" if media_type in ("series", "anime") else "movie")
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(
                    ITUNES_SEARCH_URL,
                    params={"term": query, "media": "movie" if entity == "movie" else "tvShow", "entity": entity, "limit": 6},
                )
                resp.raise_for_status()
                raw = resp.json()
            results = []
            for item in raw.get("results", []):
                title = item.get("trackName") or item.get("collectionName")
                if not title:
                    continue
                rel = item.get("releaseDate") or ""
                year = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
                rt_ms = item.get("trackTimeMillis")
                rt_min = round(int(rt_ms) / 60000) if rt_ms else None
                poster = item.get("artworkUrl100")
                if poster:
                    poster = poster.replace("100x100bb", "600x600bb")
                ext_id = str(item.get("trackId") or item.get("collectionId") or title)
                results.append(
                    {
                        "provider": "itunes",
                        "external_id": ext_id,
                        "media_type": "movie" if entity == "movie" else "series",
                        "title": title,
                        "original_title": title,
                        "release_date": rel[:10] if rel else None,
                        "release_year": year,
                        "official_runtime_minutes": rt_min,
                        "overview": item.get("longDescription") or item.get("shortDescription"),
                        "poster_url": poster,
                        "genres": [item["primaryGenreName"]] if item.get("primaryGenreName") else [],
                        "credits": [{"name": item["artistName"], "role_type": "director"}] if item.get("artistName") else [],
                        "popularity": 25.0,
                        "vote_count": 600,
                    }
                )
            out = {"provider": "itunes", "available": True, "results": results}
            self._set_cached("itunes_search", cache_key, out)
            return out
        except Exception as exc:
            return {"provider": "itunes", "available": False, "error": str(exc), "results": []}

    def search_tvmaze(self, query: str) -> dict[str, Any]:
        """100% free, no-key TVmaze API for TV shows, web series, seasons, and episodes."""
        cached = self._get_cached("tvmaze_search", query)
        if cached is not None:
            return cached
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(f"{TVMAZE_BASE}/search/shows", params={"q": query})
                resp.raise_for_status()
                raw = resp.json()
            results = []
            for entry in raw[:6]:
                show = entry.get("show") or {}
                premiered = show.get("premiered") or ""
                year = int(premiered[:4]) if len(premiered) >= 4 and premiered[:4].isdigit() else None
                img = (show.get("image") or {}).get("medium") or (show.get("image") or {}).get("original")
                results.append(
                    {
                        "provider": "tvmaze",
                        "external_id": str(show.get("id")),
                        "media_type": "series",
                        "title": show.get("name"),
                        "original_title": show.get("name"),
                        "release_date": premiered or None,
                        "release_year": year,
                        "overview": re.sub(r"<[^>]+>", "", show.get("summary") or ""),
                        "poster_url": img,
                        "genres": show.get("genres") or [],
                        "external_rating": (show.get("rating") or {}).get("average"),
                        "popularity": float(entry.get("score") or 0.0) * 10.0,
                        "vote_count": 500,
                    }
                )
            out = {"provider": "tvmaze", "available": True, "results": results}
            self._set_cached("tvmaze_search", query, out)
            return out
        except Exception as exc:
            return {"provider": "tvmaze", "available": False, "error": str(exc), "results": []}

    def fetch_tvmaze_seasons(self, show_id: str) -> dict[str, Any]:
        cached = self._get_cached("tvmaze_seasons", show_id)
        if cached is not None:
            return cached
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                show_resp = client.get(f"{TVMAZE_BASE}/shows/{show_id}")
                show_resp.raise_for_status()
                show = show_resp.json()
                s_resp = client.get(f"{TVMAZE_BASE}/shows/{show_id}/seasons")
                s_resp.raise_for_status()
                e_resp = client.get(f"{TVMAZE_BASE}/shows/{show_id}/episodes")
                e_resp.raise_for_status()
            seasons_raw = s_resp.json()
            eps_raw = e_resp.json()
            eps_by_season: dict[int, list[dict[str, Any]]] = {}
            for ep in eps_raw:
                snum = int(ep.get("season") or 1)
                eps_by_season.setdefault(snum, []).append(
                    {
                        "season_number": snum,
                        "episode_number": int(ep.get("number") or 1),
                        "name": ep.get("name") or f"Episode {ep.get('number')}",
                        "air_date": ep.get("airdate"),
                        "runtime_minutes": ep.get("runtime"),
                    }
                )
            seasons = []
            for s in seasons_raw:
                snum = int(s.get("number") or 1)
                seasons.append(
                    {
                        "season_number": snum,
                        "name": s.get("name") or f"Season {snum}",
                        "air_date": s.get("premiereDate"),
                        "episodes": eps_by_season.get(snum, []),
                    }
                )
            premiered = show.get("premiered") or ""
            year = int(premiered[:4]) if len(premiered) >= 4 and premiered[:4].isdigit() else None
            img = (show.get("image") or {}).get("original") or (show.get("image") or {}).get("medium")
            raw_status = show.get("status")
            mapped_status = "Returning Series" if raw_status == "Running" else raw_status
            data = {
                "media_type": "series",
                "title": show.get("name"),
                "release_date": premiered or None,
                "release_year": year,
                "finale_date": show.get("ended") or None,
                "series_status": mapped_status,
                "official_runtime_minutes": show.get("averageRuntime") or show.get("runtime"),
                "overview": re.sub(r"<[^>]+>", "", show.get("summary") or ""),
                "poster_url": img,
                "genres": show.get("genres") or [],
                "external_ids": {"tvmaze": str(show_id)},
                "seasons": seasons,
            }
            out = {"provider": "tvmaze", "available": True, "seasons": seasons, "data": data}
            self._set_cached("tvmaze_seasons", show_id, out)
            return out
        except Exception as exc:
            return {"provider": "tvmaze", "available": False, "error": str(exc), "seasons": [], "data": None}

    def search_wikipedia(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        """100% free, no-key Wikipedia fallback for regional, indie, or obscure films/series."""
        cache_key = f"{media_type or 'all'}:{query}"
        cached = self._get_cached("wikipedia_search", cache_key)
        if cached is not None:
            return cached
        try:
            suffix = "film" if media_type == "movie" else ("TV series" if media_type in ("series", "anime") else "film")
            with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": self.settings.wikidata_user_agent}) as client:
                resp = client.get(
                    WIKIPEDIA_API_URL,
                    params={"action": "query", "list": "search", "srsearch": f"{query} {suffix}", "format": "json", "srlimit": 4},
                )
                resp.raise_for_status()
                hits = resp.json().get("query", {}).get("search", [])
            results = []
            for h in hits:
                raw_title = h.get("title", "")
                clean_title = re.sub(r"\s*\([^)]*\)$", "", raw_title).strip()
                snippet = re.sub(r"<[^>]+>", "", h.get("snippet") or "")
                ym = re.search(r"\b(19\d{2}|20\d{2})\b", raw_title + " " + snippet)
                year = int(ym.group(1)) if ym else None
                inferred_type = "series" if re.search(r"\b(?:TV\s+series|television\s+series|web\s+series)\b", raw_title + " " + snippet, re.I) else "movie"
                if media_type and inferred_type != media_type:
                    inferred_type = media_type
                results.append(
                    {
                        "provider": "wikipedia",
                        "external_id": raw_title,
                        "media_type": inferred_type,
                        "title": clean_title,
                        "original_title": clean_title,
                        "release_year": year,
                        "overview": snippet,
                        "popularity": 5.0,
                        "vote_count": 100,
                    }
                )
            out = {"provider": "wikipedia", "available": True, "results": results}
            self._set_cached("wikipedia_search", cache_key, out)
            return out
        except Exception as exc:
            return {"provider": "wikipedia", "available": False, "error": str(exc), "results": []}

    def search_imdb_suggest(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        """Free, no-key IMDb public suggestion endpoint covering movies, series, regional & indie titles."""
        q_clean = re.sub(r"\s+", " ", query.strip().lower())
        if not q_clean:
            return {"provider": "imdb_suggest", "available": True, "results": []}
        cache_key = f"{media_type or 'all'}:{q_clean}"
        cached = self._get_cached("imdb_suggest", cache_key)
        if cached is not None:
            return cached
        first = next((ch for ch in q_clean if ch.isalnum()), "a")
        url = f"{IMDB_SUGGEST_URL}/{first}/{quote(q_clean)}.json"
        try:
            with httpx.Client(timeout=6.0, follow_redirects=True, headers={"User-Agent": self.settings.wikidata_user_agent}) as client:
                resp = client.get(url)
                resp.raise_for_status()
                items = resp.json().get("d", [])
            results = []
            for item in items:
                iid = str(item.get("id") or "")
                if not iid.startswith("tt"):
                    continue
                qid = str(item.get("qid") or item.get("q") or "").lower()
                is_series = "tv" in qid or "series" in qid or "mini" in qid
                mtype = "series" if is_series else "movie"
                if media_type == "movie" and mtype != "movie":
                    continue
                if media_type in ("series", "anime") and mtype != "series":
                    continue
                img = (item.get("i") or {}).get("imageUrl")
                stars = [s.strip() for s in str(item.get("s") or "").split(",") if s.strip()]
                results.append(
                    {
                        "provider": "imdb_suggest",
                        "external_id": iid,
                        "media_type": mtype,
                        "title": item.get("l") or query,
                        "original_title": item.get("l") or query,
                        "release_year": item.get("y"),
                        "poster_url": img,
                        "credits": [{"name": st, "role_type": "cast"} for st in stars],
                        "popularity": max(5.0, 50.0 - float(item.get("rank") or 50) / 100.0),
                        "vote_count": 500,
                    }
                )
            out = {"provider": "imdb_suggest", "available": True, "results": results[:8]}
            self._set_cached("imdb_suggest", cache_key, out)
            return out
        except Exception as exc:
            return {"provider": "imdb_suggest", "available": False, "error": str(exc), "results": []}

    def search_jikan(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        """Free, no-key Jikan (MyAnimeList) API for anime movies and series."""
        cache_key = f"{media_type or 'all'}:{query}"
        cached = self._get_cached("jikan", cache_key)
        if cached is not None:
            return cached
        try:
            with httpx.Client(timeout=6.0, follow_redirects=True) as client:
                resp = client.get(JIKAN_ANIME_URL, params={"q": query, "limit": 6, "sfw": "true"})
                resp.raise_for_status()
                items = resp.json().get("data", [])
            results = []
            for a in items:
                atype = str(a.get("type") or "").lower()
                mtype = "movie" if atype == "movie" else "anime"
                if media_type == "movie" and mtype != "movie":
                    continue
                year = a.get("year") or ((a.get("aired") or {}).get("prop", {}).get("from") or {}).get("year")
                img = ((a.get("images") or {}).get("jpg") or {}).get("large_image_url")
                results.append(
                    {
                        "provider": "jikan",
                        "external_id": str(a.get("mal_id") or ""),
                        "media_type": mtype,
                        "title": a.get("title_english") or a.get("title") or query,
                        "original_title": a.get("title"),
                        "release_year": year,
                        "overview": a.get("synopsis"),
                        "poster_url": img,
                        "genres": [g.get("name") for g in (a.get("genres") or []) if g.get("name")],
                        "external_rating": a.get("score"),
                        "popularity": float(a.get("members") or 0) / 10000.0,
                        "vote_count": int(a.get("scored_by") or 0),
                    }
                )
            out = {"provider": "jikan", "available": True, "results": results}
            self._set_cached("jikan", cache_key, out)
            return out
        except Exception as exc:
            return {"provider": "jikan", "available": False, "error": str(exc), "results": []}

    def search_all_providers(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        """Search TMDB (if configured) + iTunes + TVmaze + IMDb Suggest + Jikan + OMDb + Wikipedia."""
        combined: list[dict[str, Any]] = []
        providers_tried: list[str] = []
        any_available = False

        if self.settings.tmdb_api_key:
            providers_tried.append("tmdb")
            tmdb = self.researcher.search_tmdb(query, media_type=media_type)
            if tmdb.get("available"):
                any_available = True
                combined.extend(tmdb.get("results", []))

        # Always include free no-key iTunes (movies) & TVmaze (series) if TMDB is unconfigured or returned few results
        if len(combined) < 2:
            if media_type != "series":
                providers_tried.append("itunes")
                it = self.search_itunes(query, media_type="movie")
                if it.get("available"):
                    any_available = True
                    combined.extend(it.get("results", []))
            if media_type != "movie":
                providers_tried.append("tvmaze")
                tvm = self.search_tvmaze(query)
                if tvm.get("available"):
                    any_available = True
                    combined.extend(tvm.get("results", []))

        if len(combined) < 2:
            providers_tried.append("imdb_suggest")
            imdb_s = self.search_imdb_suggest(query, media_type=media_type)
            if imdb_s.get("available"):
                any_available = True
                combined.extend(imdb_s.get("results", []))

        if not combined or media_type == "anime":
            providers_tried.append("jikan")
            jk = self.search_jikan(query, media_type=media_type)
            if jk.get("available"):
                any_available = True
                combined.extend(jk.get("results", []))

        if not combined and media_type != "series" and self.settings.omdb_api_key:
            providers_tried.append("omdb")
            omdb = self.researcher.fetch_omdb_details(title=query)
            if omdb.get("data"):
                any_available = True
                d = omdb["data"]
                combined.append({
                    "provider": "omdb",
                    "external_id": (d.get("external_ids") or {}).get("imdb") or query,
                    "media_type": d.get("media_type", "movie"),
                    "title": d.get("title"),
                    "release_year": d.get("release_year"),
                    "official_runtime_minutes": d.get("official_runtime_minutes"),
                    "overview": d.get("overview"),
                    "poster_url": d.get("poster_url"),
                    "genres": d.get("genres", []),
                    "credits": d.get("credits", []),
                    "external_rating": d.get("external_rating"),
                    "popularity": 15.0,
                    "vote_count": 500,
                })

        if not combined:
            providers_tried.append("wikipedia")
            wiki = self.search_wikipedia(query, media_type=media_type)
            if wiki.get("available"):
                any_available = True
                combined.extend(wiki.get("results", []))

        return {
            "provider": "+".join(providers_tried) or "none",
            "available": any_available,
            "results": combined,
        }

    def fetch_details(self, candidate: dict[str, Any], media_type: str | None = None) -> dict[str, Any]:
        """Alias for fetch_candidate_details supporting optional media_type override."""
        if not isinstance(candidate, dict):
            raise ValueError("Metadata candidate must be a dictionary.")
        payload = dict(candidate)
        if media_type and not payload.get("media_type"):
            payload["media_type"] = media_type
        return self.fetch_candidate_details(payload)

    def fetch_candidate_details(self, candidate: dict[str, Any]) -> dict[str, Any]:
        """Fetch full normalized metadata for a candidate from its originating provider."""
        prov = candidate.get("provider", "tmdb")
        ext_id = str(candidate.get("external_id", ""))
        mtype = candidate.get("media_type", "movie")

        if prov == "tmdb":
            res = self.researcher.fetch_tmdb_details(ext_id, mtype)
            d = res.get("data")
            if mtype != "movie" and (not res.get("available") or not d or not d.get("seasons")) and candidate.get("title"):
                tvm = self.search_tvmaze(candidate["title"])
                if tvm.get("available") and tvm.get("results"):
                    tv_det = self.fetch_tvmaze_seasons(str(tvm["results"][0]["external_id"]))
                    if tv_det.get("available") and tv_det.get("data"):
                        if not d:
                            return tv_det
                        d["seasons"] = tv_det["data"].get("seasons") or []
                        d["series_status"] = d.get("series_status") or tv_det["data"].get("series_status")
                        d["finale_date"] = d.get("finale_date") or tv_det["data"].get("finale_date")
                        d["official_runtime_minutes"] = d.get("official_runtime_minutes") or tv_det["data"].get("official_runtime_minutes")
            return res
        if prov == "tvmaze":
            return self.fetch_tvmaze_seasons(ext_id)
        if prov in ("itunes", "omdb", "wikipedia", "imdb_suggest", "jikan"):
            ext_ids = {prov: ext_id}
            if prov == "imdb_suggest" and ext_id.startswith("tt"):
                ext_ids["imdb"] = ext_id
            data: dict[str, Any] = {
                "media_type": mtype,
                "title": candidate.get("title"),
                "original_title": candidate.get("original_title") or candidate.get("title"),
                "release_date": candidate.get("release_date"),
                "release_year": candidate.get("release_year"),
                "finale_date": candidate.get("finale_date"),
                "series_status": candidate.get("series_status"),
                "official_runtime_minutes": candidate.get("official_runtime_minutes"),
                "overview": candidate.get("overview"),
                "poster_url": candidate.get("poster_url"),
                "genres": candidate.get("genres") or [],
                "credits": candidate.get("credits") or [],
                "external_rating": candidate.get("external_rating"),
                "external_ids": ext_ids,
                "seasons": candidate.get("seasons") or [],
            }
            # Enrich from TMDB first if configured and key fields (seasons for series, runtime/overview for movies) are missing
            needs_tmdb = (mtype in ("series", "anime") and not data["seasons"]) or (
                mtype == "movie" and (not data["official_runtime_minutes"] or not data["release_date"] or not data["overview"])
            )
            if needs_tmdb and self.settings.tmdb_api_key and data.get("title"):
                tmdb_mtype = "movie" if mtype == "movie" else "series"
                ts = self.researcher.search_tmdb(data["title"], media_type=tmdb_mtype)
                t_cands = ts.get("results") or []
                if t_cands:
                    yr = data.get("release_year")
                    best_t = next((c for c in t_cands if yr and c.get("release_year") == yr), t_cands[0])
                    td = self.researcher.fetch_tmdb_details(str(best_t["external_id"]), tmdb_mtype).get("data")
                    if td:
                        for k in ("release_date", "release_year", "finale_date", "series_status", "official_runtime_minutes", "overview", "poster_url", "backdrop_url", "external_rating"):
                            data[k] = data.get(k) or td.get(k)
                        for k in ("genres", "credits", "seasons"):
                            if not data.get(k) and td.get(k):
                                data[k] = td[k]
                        data["external_ids"].update(td.get("external_ids") or {})

            # If still a series without seasons, fall back to TVmaze
            if mtype in ("series", "anime") and not data["seasons"] and data.get("title"):
                tvm = self.search_tvmaze(data["title"])
                tv_cands = tvm.get("results") or []
                if tv_cands:
                    yr = data.get("release_year")
                    best_tv = next((c for c in tv_cands if yr and c.get("release_year") == yr), tv_cands[0])
                    tvd = self.fetch_tvmaze_seasons(str(best_tv["external_id"])).get("data")
                    if tvd:
                        for k in ("release_date", "release_year", "finale_date", "series_status", "official_runtime_minutes", "overview", "poster_url"):
                            data[k] = data.get(k) or tvd.get(k)
                        if not data.get("genres") and tvd.get("genres"):
                            data["genres"] = tvd["genres"]
                        if tvd.get("seasons"):
                            data["seasons"] = tvd["seasons"]
                        data["external_ids"].update(tvd.get("external_ids") or {})

            if self.settings.omdb_api_key and data.get("title"):
                imdb_id = ext_ids.get("imdb")
                omdb = self.researcher.fetch_omdb_details(imdb_id=imdb_id, title=None if imdb_id else data["title"], year=data.get("release_year"))
                if omdb.get("data"):
                    od = omdb["data"]
                    data["official_runtime_minutes"] = data["official_runtime_minutes"] or od.get("official_runtime_minutes")
                    data["overview"] = data["overview"] or od.get("overview")
                    data["poster_url"] = data["poster_url"] or od.get("poster_url")
                    data["genres"] = data["genres"] or od.get("genres", [])
                    data["credits"] = data["credits"] or od.get("credits", [])
                    data["external_rating"] = data["external_rating"] or od.get("external_rating")
                    data["release_date"] = data["release_date"] or od.get("release_date")
            return {"provider": prov, "available": True, "data": data}
        return {"provider": prov, "available": False, "error": f"Unsupported provider: {prov}", "data": None}
