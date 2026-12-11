"""SeasonDetectionService: TMDB season/episode retrieval, released vs upcoming classification, and NLP selection."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.services.metadata_researcher import MetadataResearcher

WORD_TO_INT = {
    "one": 1, "first": 1, "two": 2, "second": 2, "three": 3, "third": 3,
    "four": 4, "fourth": 4, "five": 5, "fifth": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "pehle": 1,
}


class SeasonDetectionService:
    """Retrieves and classifies released, airing, upcoming, and special seasons from TMDB."""

    def __init__(self, researcher: MetadataResearcher, provider_svc: Any | None = None):
        self.researcher = researcher
        self.provider_svc = provider_svc

    @staticmethod
    def _is_released(air_date_str: str | None, today: date | None = None) -> bool:
        if not air_date_str:
            return False
        ref = today or date.today()
        try:
            parts = air_date_str.strip()[:10].split("-")
            if len(parts) == 3:
                return date(int(parts[0]), int(parts[1]), int(parts[2])) <= ref
        except Exception:
            return False
        return False

    def inspect_series_seasons(
        self,
        external_id: str,
        today: date | None = None,
        candidate: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fetch complete series details (TMDB / TVmaze / fallback) and classify released, upcoming, and special seasons."""
        if candidate is not None and self.provider_svc is not None:
            detail = self.provider_svc.fetch_candidate_details(candidate)
        else:
            detail = self.researcher.fetch_tmdb_details(external_id, "series")
        data = detail.get("data")
        if not detail.get("available") or not data:
            return {
                "available": False,
                "error": detail.get("error") or "Could not retrieve series season information.",
                "data": None,
            }

        released: list[dict[str, Any]] = []
        upcoming: list[dict[str, Any]] = []
        specials: list[dict[str, Any]] = []

        for s in data.get("seasons", []):
            snum = int(s.get("season_number", 0))
            if snum == 0:
                specials.append({**s, "release_status": "special"})
            elif self._is_released(s.get("air_date"), today=today):
                released.append({**s, "release_status": "released"})
            else:
                upcoming.append({**s, "release_status": "upcoming"})

        return {
            "available": True,
            "data": data,
            "released_seasons": released,
            "upcoming_seasons": upcoming,
            "specials": specials,
            "released_count": len(released),
            "upcoming_count": len(upcoming),
        }

    @staticmethod
    def normalize_season_speech(text: str) -> str:
        """Correct STT slip 'session/sessions' -> 'season/seasons' in series context."""
        return re.sub(r"\bsessions?\b", lambda m: "seasons" if m.group(0).lower().endswith("s") else "season", text, flags=re.I)

    @classmethod
    def parse_watched_seasons_answer(cls, text: str, released_numbers: list[int]) -> dict[str, Any]:
        """Parse natural English/Hindi/Hinglish answers for which seasons were watched."""
        sorted_nums = sorted(released_numbers)
        norm = cls.normalize_season_speech(text.strip())
        low = norm.lower()

        # 1. None / haven't watched any
        if re.search(r"\b(?:none|nothing|zero|haven'?t watched any|not watched any|koi nahi|ek bhi nahi|nahi dekha)\b", low):
            return {"watched_seasons": [], "watching_seasons": [], "pending_seasons": list(sorted_nums)}

        # 2. Entire series / all seasons
        if re.search(r"\b(?:all|entire|sab|poora|pura)\b", low) and not re.search(r"\b(?:except|but|chhod|sirf|only)\b", low):
            return {"watched_seasons": list(sorted_nums), "watching_seasons": [], "pending_seasons": []}

        # 3. Everything except the last/final season
        if re.search(r"\bexcept\s+(?:the\s+)?(?:last|final)\b", low):
            if len(sorted_nums) > 1:
                return {"watched_seasons": sorted_nums[:-1], "watching_seasons": [], "pending_seasons": [sorted_nums[-1]]}
            return {"watched_seasons": [], "watching_seasons": [], "pending_seasons": list(sorted_nums)}

        # 4. Currently watching season X (e.g. "I am currently watching season 4")
        curr_m = re.search(r"\bcurrently\s+watching\s+(?:season\s+)?(\d+)\b", low)
        if curr_m:
            cur_s = int(curr_m.group(1))
            if cur_s in sorted_nums:
                watched = [s for s in sorted_nums if s < cur_s]
                pend = [s for s in sorted_nums if s > cur_s]
                return {"watched_seasons": watched, "watching_seasons": [cur_s], "pending_seasons": pend}

        # 5. Range: "season 1 se 3 tak" / "seasons 1 to 4" / "1-4"
        range_m = re.search(r"\b(\d+)\s*(?:to|se|-)\s*(\d+)\b", low)
        if range_m:
            start_s, end_s = int(range_m.group(1)), int(range_m.group(2))
            watched = [s for s in sorted_nums if start_s <= s <= end_s]
            if watched:
                pend = [s for s in sorted_nums if s not in watched]
                return {"watched_seasons": watched, "watching_seasons": [], "pending_seasons": pend}

        # 6. First N seasons: "first three seasons", "pehle 3 seasons", "only first 4"
        first_m = re.search(r"\b(?:first|pehle)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b", low)
        if first_m:
            raw_n = first_m.group(1)
            n = int(raw_n) if raw_n.isdigit() else WORD_TO_INT.get(raw_n, 0)
            if n > 0:
                watched = sorted_nums[:n]
                pend = [s for s in sorted_nums if s not in watched]
                return {"watched_seasons": watched, "watching_seasons": [], "pending_seasons": pend}

        # 7. Explicit list: "seasons 1, 2, 3 and 4", "season 3 and 4", "only season 1"
        nums = [int(x) for x in re.findall(r"\b(\d+)\b", low)]
        if nums:
            watched = sorted(set(n for n in nums if n in sorted_nums))
            if watched:
                pend = [s for s in sorted_nums if s not in watched]
                return {"watched_seasons": watched, "watching_seasons": [], "pending_seasons": pend}

        return {"watched_seasons": [], "watching_seasons": [], "pending_seasons": [], "unclear": True}
