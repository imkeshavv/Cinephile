"""FranchiseRecognitionService: Dedicated movie franchise & cinematic universe detection + bulk addition."""
from __future__ import annotations

import re
from typing import Any


FRANCHISE_CATALOG: dict[str, dict[str, Any]] = {
    "iron_man": {
        "name": "Iron Man",
        "aliases": ["iron man", "ironman", "tony stark"],
        "scope_question": None,
        "titles": [
            ("Iron Man", 2008),
            ("Iron Man 2", 2010),
            ("Iron Man 3", 2013),
        ],
    },
    "marvel": {
        "name": "Marvel Cinematic Universe",
        "aliases": ["marvel", "mcu", "marvel cinematic universe", "avengers universe"],
        "scope_question": None,
        "titles": [
            ("Iron Man", 2008),
            ("The Incredible Hulk", 2008),
            ("Iron Man 2", 2010),
            ("Thor", 2011),
            ("Captain America: The First Avenger", 2011),
            ("The Avengers", 2012),
            ("Iron Man 3", 2013),
            ("Thor: The Dark World", 2013),
            ("Captain America: The Winter Soldier", 2014),
            ("Guardians of the Galaxy", 2014),
            ("Avengers: Age of Ultron", 2015),
            ("Ant-Man", 2015),
            ("Captain America: Civil War", 2016),
            ("Doctor Strange", 2016),
            ("Guardians of the Galaxy Vol. 2", 2017),
            ("Spider-Man: Homecoming", 2017),
            ("Thor: Ragnarok", 2017),
            ("Black Panther", 2018),
            ("Avengers: Infinity War", 2018),
            ("Ant-Man and the Wasp", 2018),
            ("Captain Marvel", 2019),
            ("Avengers: Endgame", 2019),
            ("Spider-Man: Far From Home", 2019),
        ],
    },
    "avengers": {
        "name": "Avengers",
        "aliases": ["avengers", "the avengers"],
        "scope_question": None,
        "titles": [
            ("The Avengers", 2012),
            ("Avengers: Age of Ultron", 2015),
            ("Avengers: Infinity War", 2018),
            ("Avengers: Endgame", 2019),
        ],
    },
    "captain_america": {
        "name": "Captain America",
        "aliases": ["captain america"],
        "scope_question": None,
        "titles": [
            ("Captain America: The First Avenger", 2011),
            ("Captain America: The Winter Soldier", 2014),
            ("Captain America: Civil War", 2016),
        ],
    },
    "thor": {
        "name": "Thor",
        "aliases": ["thor"],
        "scope_question": None,
        "titles": [
            ("Thor", 2011),
            ("Thor: The Dark World", 2013),
            ("Thor: Ragnarok", 2017),
            ("Thor: Love and Thunder", 2022),
        ],
    },
    "guardians": {
        "name": "Guardians of the Galaxy",
        "aliases": ["guardians of the galaxy", "guardians"],
        "scope_question": None,
        "titles": [
            ("Guardians of the Galaxy", 2014),
            ("Guardians of the Galaxy Vol. 2", 2017),
            ("Guardians of the Galaxy Vol. 3", 2023),
        ],
    },
    "harry_potter": {
        "name": "Harry Potter",
        "aliases": ["harry potter", "wizarding world"],
        "scope_question": None,
        "titles": [
            ("Harry Potter and the Philosopher's Stone", 2001),
            ("Harry Potter and the Chamber of Secrets", 2002),
            ("Harry Potter and the Prisoner of Azkaban", 2004),
            ("Harry Potter and the Goblet of Fire", 2005),
            ("Harry Potter and the Order of the Phoenix", 2007),
            ("Harry Potter and the Half-Blood Prince", 2009),
            ("Harry Potter and the Deathly Hallows – Part 1", 2010),
            ("Harry Potter and the Deathly Hallows – Part 2", 2011),
        ],
        "spinoffs": [
            ("Fantastic Beasts and Where to Find Them", 2016),
            ("Fantastic Beasts: The Crimes of Grindelwald", 2018),
            ("Fantastic Beasts: The Secrets of Dumbledore", 2022),
        ],
    },
    "fast_furious": {
        "name": "Fast & Furious",
        "aliases": ["fast & furious", "fast and furious", "fast saga"],
        "scope_question": "Do you want the main Fast & Furious movies only, or should I include the official spin-offs (Hobbs & Shaw) too?",
        "titles": [
            ("The Fast and the Furious", 2001),
            ("2 Fast 2 Furious", 2003),
            ("The Fast and the Furious: Tokyo Drift", 2006),
            ("Fast & Furious", 2009),
            ("Fast Five", 2011),
            ("Fast & Furious 6", 2013),
            ("Furious 7", 2015),
            ("The Fate of the Furious", 2017),
            ("F9", 2021),
            ("Fast X", 2023),
        ],
        "spinoffs": [
            ("Fast & Furious Presents: Hobbs & Shaw", 2019),
        ],
    },
    "john_wick": {
        "name": "John Wick",
        "aliases": ["john wick"],
        "scope_question": None,
        "titles": [
            ("John Wick", 2014),
            ("John Wick: Chapter 2", 2017),
            ("John Wick: Chapter 3 – Parabellum", 2019),
            ("John Wick: Chapter 4", 2023),
        ],
    },
    "mission_impossible": {
        "name": "Mission: Impossible",
        "aliases": ["mission impossible", "mission: impossible"],
        "scope_question": None,
        "titles": [
            ("Mission: Impossible", 1996),
            ("Mission: Impossible 2", 2000),
            ("Mission: Impossible III", 2006),
            ("Mission: Impossible – Ghost Protocol", 2011),
            ("Mission: Impossible – Rogue Nation", 2015),
            ("Mission: Impossible – Fallout", 2018),
            ("Mission: Impossible – Dead Reckoning Part One", 2023),
        ],
    },
    "lotr": {
        "name": "The Lord of the Rings",
        "aliases": ["lord of the rings", "lotr"],
        "scope_question": None,
        "titles": [
            ("The Lord of the Rings: The Fellowship of the Ring", 2001),
            ("The Lord of the Rings: The Two Towers", 2002),
            ("The Lord of the Rings: The Return of the King", 2003),
        ],
    },
    "hobbit": {
        "name": "The Hobbit",
        "aliases": ["the hobbit", "hobbit"],
        "scope_question": None,
        "titles": [
            ("The Hobbit: An Unexpected Journey", 2012),
            ("The Hobbit: The Desolation of Smaug", 2013),
            ("The Hobbit: The Battle of the Five Armies", 2014),
        ],
    },
    "jurassic": {
        "name": "Jurassic Park / Jurassic World",
        "aliases": ["jurassic park", "jurassic world", "jurassic"],
        "scope_question": None,
        "titles": [
            ("Jurassic Park", 1993),
            ("The Lost World: Jurassic Park", 1997),
            ("Jurassic Park III", 2001),
            ("Jurassic World", 2015),
            ("Jurassic World: Fallen Kingdom", 2018),
            ("Jurassic World Dominion", 2022),
        ],
    },
    "transformers": {
        "name": "Transformers",
        "aliases": ["transformers"],
        "scope_question": None,
        "titles": [
            ("Transformers", 2007),
            ("Transformers: Revenge of the Fallen", 2009),
            ("Transformers: Dark of the Moon", 2011),
            ("Transformers: Age of Extinction", 2014),
            ("Transformers: The Last Knight", 2017),
            ("Bumblebee", 2018),
            ("Transformers: Rise of the Beasts", 2023),
        ],
    },
    "hunger_games": {
        "name": "The Hunger Games",
        "aliases": ["hunger games", "the hunger games"],
        "scope_question": None,
        "titles": [
            ("The Hunger Games", 2012),
            ("The Hunger Games: Catching Fire", 2013),
            ("The Hunger Games: Mockingjay – Part 1", 2014),
            ("The Hunger Games: Mockingjay – Part 2", 2015),
            ("The Hunger Games: The Ballad of Songbirds & Snakes", 2023),
        ],
    },
    "pirates": {
        "name": "Pirates of the Caribbean",
        "aliases": ["pirates of the caribbean", "pirates"],
        "scope_question": None,
        "titles": [
            ("Pirates of the Caribbean: The Curse of the Black Pearl", 2003),
            ("Pirates of the Caribbean: Dead Man's Chest", 2006),
            ("Pirates of the Caribbean: At World's End", 2007),
            ("Pirates of the Caribbean: On Stranger Tides", 2011),
            ("Pirates of the Caribbean: Dead Men Tell No Tales", 2017),
        ],
    },
    "star_wars": {
        "name": "Star Wars (Skywalker Saga)",
        "aliases": ["star wars"],
        "scope_question": None,
        "titles": [
            ("Star Wars", 1977),
            ("The Empire Strikes Back", 1980),
            ("Return of the Jedi", 1983),
            ("Star Wars: Episode I – The Phantom Menace", 1999),
            ("Star Wars: Episode II – Attack of the Clones", 2002),
            ("Star Wars: Episode III – Revenge of the Sith", 2005),
            ("Star Wars: The Force Awakens", 2015),
            ("Star Wars: The Last Jedi", 2017),
            ("Star Wars: The Rise of Skywalker", 2019),
        ],
    },
}


class FranchiseRecognitionService:
    """Detects franchise collection requests and bulk-adds deduplicated movie collections."""

    @staticmethod
    def detect_franchise(text: str) -> dict[str, Any] | None:
        low = re.sub(r"[^a-z0-9&\s:]", " ", text.lower())
        low = " ".join(low.split())
        # Trigger on explicit franchise/collection cues OR known franchise names
        has_bulk_cue = bool(
            re.search(
                r"\b(?:let'?s\s+go|all\s+.+?\s+movies|complete|collection|franchise|universe|movies|films)\b",
                low,
            )
            or re.match(r"^(?:yo\s+orbit|hey\s+orbit|orbit)[,:\s]+(?:let'?s\s+go\s+)?", text.lower())
        )
        # Do not hijack single-movie queries with a specific year or sequel number like "Iron Man 2"
        if re.search(r"\b(?:19\d{2}|20\d{2}|part\s+\d|chapter\s+\d|\b[2-9]\b)\b", low) and "all " not in low:
            return None

        best: tuple[int, str, dict[str, Any]] | None = None
        for key, entry in FRANCHISE_CATALOG.items():
            for alias in entry["aliases"]:
                if re.search(rf"\b{re.escape(alias)}\b", low):
                    # Require bulk/franchise cue unless it's a pure universe name like Marvel / MCU / Star Wars or explicit "Fast & Furious"
                    is_universe_only = (
                        key in ("marvel", "lotr", "star_wars")
                        or (key == "fast_furious" and ("&" in text or "saga" in low))
                    )
                    if has_bulk_cue or is_universe_only or low.strip() == alias:
                        if best is None or len(alias) > best[0]:
                            best = (len(alias), key, entry)
        if not best:
            return None
        _, key, entry = best
        if key == "harry_potter" and "wizarding world" in low:
            return {
                "key": key,
                "name": "Wizarding World",
                "titles": list(entry["titles"]) + list(entry.get("spinoffs", [])),
                "scope_question": None,
            }
        return {
            "key": key,
            "name": entry["name"],
            "titles": list(entry["titles"]),
            "spinoffs": list(entry.get("spinoffs", [])),
            "scope_question": entry.get("scope_question"),
        }

    @staticmethod
    def bulk_add_franchise(
        franchise_name: str,
        title_specs: list[tuple[str, int]],
        watched: bool,
        watch_status: Any,
        provider_svc: Any | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Add every movie in a franchise collection safely without creating duplicates or overwriting progress."""
        added = 0
        existing = 0
        results: list[dict[str, Any]] = []
        for title, year in title_specs:
            meta: dict[str, Any] = {
                "title": title,
                "media_type": "movie",
                "release_year": year,
                "release_date": f"{year}-01-01",
                "belongs_to_collection": franchise_name,
            }
            if provider_svc is not None:
                try:
                    sr = provider_svc.search_all_providers(title, media_type="movie")
                    cands = sr.get("results") or []
                    match = next((c for c in cands if c.get("release_year") == year), cands[0] if cands else None)
                    if match:
                        det = provider_svc.fetch_candidate_details(match)
                        if det.get("available") and det.get("data"):
                            meta = {**det["data"], "belongs_to_collection": franchise_name}
                except Exception:
                    pass
            res = watch_status.add_movie_with_status(meta, watched=watched, rewatch=False, user_id=user_id)
            if res.get("created"):
                added += 1
            else:
                existing += 1
            results.append({"title": title, "year": year, "status": res.get("status")})
        return {
            "franchise": franchise_name,
            "total": len(title_specs),
            "added_count": added,
            "existing_count": existing,
            "watched": watched,
            "items": results,
        }
