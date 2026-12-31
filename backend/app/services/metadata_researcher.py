"""MetadataResearcher: Live multi-source metadata fetcher (TMDB, OMDb, Wikidata) with retries."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import Settings

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w500"
TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w1280"
OMDB_BASE = "https://www.omdbapi.com/"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"


class MetadataResearcher:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.timeout = max(20.0, settings.metadata_request_timeout)
        self._client = httpx.Client(timeout=self.timeout, follow_redirects=True)

    def close(self) -> None:
        self._client.close()

    def _get_with_retry(self, url: str, params: dict[str, Any], headers: dict[str, str] | None = None, attempts: int = 3) -> httpx.Response:
        last_exc: Exception | None = None
        for idx in range(attempts):
            try:
                resp = self._client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                return resp
            except Exception as exc:
                last_exc = exc
                if idx < attempts - 1:
                    time.sleep(0.6 * (idx + 1))
        raise last_exc or RuntimeError("Request failed")

    def search_tmdb(self, query: str, media_type: str | None = None) -> dict[str, Any]:
        if not self.settings.tmdb_api_key:
            return {
                "provider": "tmdb",
                "available": False,
                "error": "TMDB_API_KEY is not configured in environment variables.",
                "results": [],
            }
        endpoint = "/search/multi"
        if media_type == "movie":
            endpoint = "/search/movie"
        elif media_type in ("series", "anime"):
            endpoint = "/search/tv"
        try:
            resp = self._get_with_retry(
                f"{TMDB_BASE}{endpoint}",
                params={"api_key": self.settings.tmdb_api_key, "query": query, "include_adult": "false"},
            )
            data = resp.json()
            candidates = []
            for item in data.get("results", [])[:8]:
                mtype = item.get("media_type") or ("movie" if media_type == "movie" else "tv")
                if mtype not in ("movie", "tv"):
                    continue
                norm_type = "movie" if mtype == "movie" else "series"
                release = item.get("release_date") or item.get("first_air_date") or ""
                year = int(release[:4]) if len(release) >= 4 and release[:4].isdigit() else None
                candidates.append(
                    {
                        "provider": "tmdb",
                        "external_id": str(item["id"]),
                        "media_type": norm_type,
                        "title": item.get("title") or item.get("name"),
                        "original_title": item.get("original_title") or item.get("original_name"),
                        "release_date": release or None,
                        "release_year": year,
                        "overview": item.get("overview"),
                        "poster_url": f"{TMDB_IMG_BASE}{item['poster_path']}" if item.get("poster_path") else None,
                        "external_rating": item.get("vote_average"),
                        "popularity": float(item.get("popularity") or 0.0),
                        "vote_count": int(item.get("vote_count") or 0),
                    }
                )
            return {
                "provider": "tmdb",
                "available": True,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "results": candidates,
            }
        except Exception as exc:
            return {"provider": "tmdb", "available": False, "error": str(exc), "results": []}

    def fetch_tmdb_details(self, external_id: str, media_type: str) -> dict[str, Any]:
        if not self.settings.tmdb_api_key:
            return {
                "provider": "tmdb",
                "available": False,
                "error": "TMDB_API_KEY is not configured.",
                "data": None,
            }
        tmdb_type = "movie" if media_type == "movie" else "tv"
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.get(
                    f"{TMDB_BASE}/{tmdb_type}/{external_id}",
                    params={
                        "api_key": self.settings.tmdb_api_key,
                        "append_to_response": "credits,external_ids,keywords",
                    },
                )
                resp.raise_for_status()
                raw = resp.json()

                seasons_data = []
                if tmdb_type == "tv":
                    for s in raw.get("seasons", []):
                        s_num = s.get("season_number", 0)
                        if s_num < 0:
                            continue
                        episodes = []
                        try:
                            s_resp = client.get(
                                f"{TMDB_BASE}/tv/{external_id}/season/{s_num}",
                                params={"api_key": self.settings.tmdb_api_key},
                            )
                            s_resp.raise_for_status()
                            for ep in s_resp.json().get("episodes", []):
                                episodes.append(
                                    {
                                        "season_number": s_num,
                                        "episode_number": ep.get("episode_number"),
                                        "name": ep.get("name") or f"Episode {ep.get('episode_number')}",
                                        "overview": ep.get("overview"),
                                        "air_date": ep.get("air_date"),
                                        "runtime_minutes": ep.get("runtime"),
                                        "still_url": f"{TMDB_IMG_BASE}{ep['still_path']}" if ep.get("still_path") else None,
                                    }
                                )
                        except Exception:
                            pass
                        seasons_data.append(
                            {
                                "season_number": s_num,
                                "name": s.get("name"),
                                "overview": s.get("overview"),
                                "air_date": s.get("air_date"),
                                "poster_url": f"{TMDB_IMG_BASE}{s['poster_path']}" if s.get("poster_path") else None,
                                "episodes": episodes,
                            }
                        )

            credits = []
            for crew in raw.get("credits", {}).get("crew", []):
                job = (crew.get("job") or "").lower()
                if job == "director":
                    role = "director"
                elif job in ("writer", "screenplay", "story"):
                    role = "writer"
                elif job == "director of photography":
                    role = "cinematographer"
                elif job == "original music composer":
                    role = "composer"
                else:
                    continue
                credits.append(
                    {
                        "name": crew.get("name"),
                        "role_type": role,
                        "external_tmdb_id": str(crew.get("id")) if crew.get("id") else None,
                    }
                )
            for idx, cast in enumerate(raw.get("credits", {}).get("cast", [])[:15]):
                credits.append(
                    {
                        "name": cast.get("name"),
                        "role_type": "cast",
                        "character_name": cast.get("character"),
                        "billing_order": idx + 1,
                        "external_tmdb_id": str(cast.get("id")) if cast.get("id") else None,
                    }
                )

            release_date = raw.get("release_date") or raw.get("first_air_date")
            release_year = int(release_date[:4]) if release_date and len(release_date) >= 4 else None
            ext_ids = {"tmdb": str(raw.get("id"))}
            imdb_id = raw.get("imdb_id") or (raw.get("external_ids") or {}).get("imdb_id")
            if imdb_id:
                ext_ids["imdb"] = imdb_id
            wikidata_id = (raw.get("external_ids") or {}).get("wikidata_id")
            if wikidata_id:
                ext_ids["wikidata"] = wikidata_id

            runtime = raw.get("runtime")
            if not runtime and raw.get("episode_run_time"):
                runtime = raw["episode_run_time"][0]

            return {
                "provider": "tmdb",
                "available": True,
                "confidence": 0.95,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "media_type": "movie" if tmdb_type == "movie" else "series",
                    "title": raw.get("title") or raw.get("name"),
                    "original_title": raw.get("original_title") or raw.get("original_name"),
                    "release_date": release_date,
                    "release_year": release_year,
                    "finale_date": raw.get("last_air_date"),
                    "series_status": raw.get("status"),
                    "official_runtime_minutes": runtime,
                    "overview": raw.get("overview"),
                    "tagline": raw.get("tagline"),
                    "poster_url": f"{TMDB_IMG_BASE}{raw['poster_path']}" if raw.get("poster_path") else None,
                    "backdrop_url": f"{TMDB_BACKDROP_BASE}{raw['backdrop_path']}" if raw.get("backdrop_path") else None,
                    "original_language": raw.get("original_language"),
                    "languages": [l.get("english_name") or l.get("name") for l in raw.get("spoken_languages", []) if l.get("english_name") or l.get("name")],
                    "countries": [c.get("name") for c in raw.get("production_countries", []) if c.get("name")],
                    "production_companies": [p.get("name") for p in raw.get("production_companies", []) if p.get("name")],
                    "budget": raw.get("budget") or None,
                    "box_office": raw.get("revenue") or None,
                    "genres": [g["name"] for g in raw.get("genres", []) if g.get("name")],
                    "credits": credits,
                    "seasons": seasons_data,
                    "external_ids": ext_ids,
                    "external_rating": raw.get("vote_average"),
                    "belongs_to_collection": (raw.get("belongs_to_collection") or {}).get("name"),
                },
            }
        except Exception as exc:
            return {"provider": "tmdb", "available": False, "error": str(exc), "data": None}

    def fetch_omdb_details(self, title: str, year: int | None = None, imdb_id: str | None = None) -> dict[str, Any]:
        if not self.settings.omdb_api_key:
            return {
                "provider": "omdb",
                "available": False,
                "error": "OMDB_API_KEY is not configured in environment variables.",
                "data": None,
            }
        params: dict[str, Any] = {"apikey": self.settings.omdb_api_key, "plot": "full"}
        if imdb_id:
            params["i"] = imdb_id
        else:
            params["t"] = title
            if year:
                params["y"] = str(year)
        try:
            resp = self._get_with_retry(OMDB_BASE, params=params, attempts=2)
            raw = resp.json()
            if raw.get("Response") != "True":
                return {"provider": "omdb", "available": True, "error": raw.get("Error"), "data": None}
            runtime_str = raw.get("Runtime", "")
            runtime = int(runtime_str.split()[0]) if runtime_str and runtime_str.split()[0].isdigit() else None
            awards = [raw["Awards"]] if raw.get("Awards") and raw["Awards"] != "N/A" else []
            rating = float(raw["imdbRating"]) if raw.get("imdbRating") and raw["imdbRating"] != "N/A" else None
            genres = [g.strip() for g in (raw.get("Genre") or "").split(",") if g.strip() and g.strip() != "N/A"]
            languages = [l.strip() for l in (raw.get("Language") or "").split(",") if l.strip() and l.strip() != "N/A"]
            countries = [c.strip() for c in (raw.get("Country") or "").split(",") if c.strip() and c.strip() != "N/A"]
            credits = []
            for d in (raw.get("Director") or "").split(","):
                if d.strip() and d.strip() != "N/A":
                    credits.append({"name": d.strip(), "role_type": "director"})
            for idx, a in enumerate((raw.get("Actors") or "").split(",")):
                if a.strip() and a.strip() != "N/A":
                    credits.append({"name": a.strip(), "role_type": "cast", "billing_order": idx + 1})
            poster = raw.get("Poster") if raw.get("Poster") and raw.get("Poster") != "N/A" else None
            overview = raw.get("Plot") if raw.get("Plot") and raw.get("Plot") != "N/A" else None
            omdb_type = "series" if raw.get("Type") == "series" else "movie"
            return {
                "provider": "omdb",
                "available": True,
                "confidence": 0.85,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "media_type": omdb_type,
                    "title": raw.get("Title"),
                    "release_year": int(raw["Year"][:4]) if raw.get("Year", "")[:4].isdigit() else None,
                    "official_runtime_minutes": runtime,
                    "overview": overview,
                    "poster_url": poster,
                    "genres": genres,
                    "languages": languages,
                    "countries": countries,
                    "credits": credits,
                    "awards": awards,
                    "external_rating": rating,
                    "external_ids": {"imdb": raw["imdbID"]} if raw.get("imdbID") else {},
                },
            }
        except Exception as exc:
            return {"provider": "omdb", "available": False, "error": str(exc), "data": None}

    def fetch_wikidata_relationships(self, wikidata_id: str | None) -> dict[str, Any]:
        if not wikidata_id:
            return {"provider": "wikidata", "available": False, "error": "No Wikidata ID available.", "relationships": []}
        try:
            resp = self._get_with_retry(
                WIKIDATA_API,
                params={"action": "wbgetentities", "ids": wikidata_id, "props": "claims", "format": "json"},
                headers={"User-Agent": self.settings.wikidata_user_agent},
                attempts=2,
            )
            entity = resp.json().get("entities", {}).get(wikidata_id, {})
            claims = entity.get("claims", {})
            rels = []
            for prop, rtype in (("P155", "prequel"), ("P156", "sequel"), ("P179", "shared_universe")):
                for claim in claims.get(prop, []):
                    target_id = claim.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
                    if target_id:
                        rels.append({"relationship_type": rtype, "target_wikidata_id": target_id})
            return {
                "provider": "wikidata",
                "available": True,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "relationships": rels,
            }
        except Exception as exc:
            return {"provider": "wikidata", "available": False, "error": str(exc), "relationships": []}
