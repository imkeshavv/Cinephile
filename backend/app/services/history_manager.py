"""HistoryManager: Viewing events, watch sessions, partial/multi-episode logs, and NLP command parsing."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger("orbit.history")

from app.db.database import DatabaseManager, json_loads_safe
from app.services.rewatch_manager import RewatchManager
from app.services.title_resolver import TitleResolver

WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


class HistoryManager:
    def __init__(self, db: DatabaseManager, rewatch_manager: RewatchManager, resolver: TitleResolver):
        self.db = db
        self.rewatch_manager = rewatch_manager
        self.resolver = resolver

    def record_session(
        self,
        title_id: int,
        watched_at: str | None = None,
        started_at: str | None = None,
        ended_at: str | None = None,
        actual_minutes_watched: int | None = None,
        actual_seconds_watched: int | None = None,
        episode_ids: list[int] | None = None,
        is_partial: bool = False,
        complete_event: bool = False,
        confirm_rewatch: bool = False,
        is_historical_import: bool = False,
        notes: str | None = None,
        source: str = "manual",
        user_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            return self._record_session_impl(
                title_id=title_id,
                watched_at=watched_at,
                started_at=started_at,
                ended_at=ended_at,
                actual_minutes_watched=actual_minutes_watched,
                actual_seconds_watched=actual_seconds_watched,
                episode_ids=episode_ids,
                is_partial=is_partial,
                complete_event=complete_event,
                confirm_rewatch=confirm_rewatch,
                is_historical_import=is_historical_import,
                notes=notes,
                source=source,
                user_id=user_id,
            )
        except ValueError:
            raise
        except Exception:
            logger.exception("[ORBIT:HISTORY] record_session failed title_id=%s", title_id)
            raise

    def _record_session_impl(
        self,
        title_id: int,
        watched_at: str | None = None,
        started_at: str | None = None,
        ended_at: str | None = None,
        actual_minutes_watched: int | None = None,
        actual_seconds_watched: int | None = None,
        episode_ids: list[int] | None = None,
        is_partial: bool = False,
        complete_event: bool = False,
        confirm_rewatch: bool = False,
        is_historical_import: bool = False,
        notes: str | None = None,
        source: str = "manual",
        user_id: int | None = None,
    ) -> dict[str, Any]:
        ts = watched_at or datetime.now(timezone.utc).isoformat()
        episode_ids = episode_ids or []

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            title = self.db.fetchone(conn, "SELECT * FROM titles WHERE id = ?", (title_id,))
            if not title:
                raise ValueError(f"Title {title_id} not found")
            logger.info(
                "[ORBIT:HISTORY] record_session start title_id=%s media_type=%s is_partial=%s episodes=%s",
                title_id,
                title.get("media_type"),
                is_partial,
                len(episode_ids),
            )

            dedupe_raw = f"{uid}|{title_id}|{ts[:16]}|{actual_minutes_watched}|{sorted(episode_ids)}|{source}"
            dedupe_hash = hashlib.sha256(dedupe_raw.encode("utf-8")).hexdigest()[:32]
            if is_historical_import:
                dup = self.db.fetchone(conn, "SELECT id FROM watch_sessions WHERE dedupe_hash = ?", (dedupe_hash,))
                if dup:
                    return {"status": "duplicate_skipped", "session_id": dup["id"]}

            if title["media_type"] == "movie" or not episode_ids:
                intent = self.rewatch_manager.check_rewatch_intent(
                    conn, uid, title_id, confirm_rewatch=confirm_rewatch, is_historical_import=is_historical_import
                )
                if intent.get("needs_confirmation"):
                    return {
                        "status": "needs_rewatch_confirmation",
                        "title_id": title_id,
                        "title": title["title"],
                        "existing_completed_count": intent["existing_completed_count"],
                        "message": intent["message"],
                    }
            else:
                intent = {"needs_confirmation": False, "is_rewatch": False}

            if actual_seconds_watched is not None:
                if actual_minutes_watched is None:
                    actual_minutes_watched = round(actual_seconds_watched / 60)
            elif actual_minutes_watched is not None:
                actual_seconds_watched = int(actual_minutes_watched) * 60
            else:
                if episode_ids:
                    placeholders = ",".join("?" for _ in episode_ids)
                    ep_rows = self.db.fetchall(
                        conn,
                        f"SELECT runtime_minutes, runtime_seconds FROM episodes WHERE id IN ({placeholders})",
                        tuple(episode_ids),
                    )
                    actual_seconds_watched = sum(
                        int(e.get("runtime_seconds") or ((e.get("runtime_minutes") or title.get("official_runtime_minutes") or 0) * 60))
                        for e in ep_rows
                    )
                    actual_minutes_watched = round(actual_seconds_watched / 60)
                else:
                    actual_seconds_watched = int(title.get("official_runtime_seconds") or ((title.get("official_runtime_minutes") or 0) * 60))
                    actual_minutes_watched = round(actual_seconds_watched / 60)

            active_event = intent.get("active_event")
            if not active_event:
                active_event = self.db.fetchone(
                    conn,
                    "SELECT * FROM viewing_events WHERE user_id = ? AND title_id = ? AND scope_type = 'title' AND status = 'in_progress' ORDER BY id DESC LIMIT 1",
                    (uid, title_id),
                )

            if active_event and not is_historical_import:
                event_id = int(active_event["id"])
                new_total_minutes = int(active_event["total_actual_minutes"] or 0) + int(actual_minutes_watched)
                new_total_seconds = int(active_event.get("total_actual_seconds") or (int(active_event["total_actual_minutes"] or 0) * 60)) + int(actual_seconds_watched)
            else:
                completed_count_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS cnt FROM viewing_events WHERE user_id = ? AND title_id = ? AND scope_type = 'title' AND status = 'completed'",
                    (uid, title_id),
                )
                prior_completed = int(completed_count_row["cnt"]) if completed_count_row else 0
                is_rewatch = (prior_completed > 0) and (not is_historical_import or confirm_rewatch)
                event_num = prior_completed + 1
                rewatch_num = prior_completed if is_rewatch else 0
                event_id = self.db.insert_returning_id(
                    conn,
                    """
                    INSERT INTO viewing_events (
                        user_id, title_id, scope_type, event_number, is_rewatch, rewatch_number,
                        status, started_at, total_actual_minutes, total_actual_seconds, notes, source
                    ) VALUES (?, ?, 'title', ?, ?, ?, 'in_progress', ?, ?, ?, ?, ?)
                    """,
                    (uid, title_id, event_num, 1 if is_rewatch else 0, rewatch_num, ts, actual_minutes_watched, actual_seconds_watched, notes, source),
                )
                new_total_minutes = int(actual_minutes_watched)
                new_total_seconds = int(actual_seconds_watched)

            completion_pct = 0.0
            should_complete = False
            if title["media_type"] == "movie":
                official_rt = title.get("official_runtime_minutes")
                if complete_event or not is_partial:
                    completion_pct = 100.0
                    should_complete = True
                elif official_rt and official_rt > 0:
                    completion_pct = round(min(99.0, (new_total_minutes / official_rt) * 100.0), 1)
            else:
                for ep_id in episode_ids:
                    wp = self.db.fetchone(
                        conn,
                        "SELECT * FROM watch_progress WHERE user_id = ? AND episode_id = ?",
                        (uid, ep_id),
                    )
                    if wp:
                        new_wc = int(wp["watch_count"]) + 1
                        new_rc = int(wp["repeat_count"]) + (1 if wp["watched"] else 0)
                        self.db.execute(
                            conn,
                            "UPDATE watch_progress SET watched = 1, watch_count = ?, repeat_count = ?, last_watched_at = ?, updated_at = datetime('now') WHERE id = ?",
                            (new_wc, new_rc, ts, wp["id"]),
                        )
                    else:
                        self.db.execute(
                            conn,
                            "INSERT INTO watch_progress (user_id, title_id, episode_id, watched, watch_count, repeat_count, last_watched_at) VALUES (?, ?, ?, 1, 1, 0, ?)",
                            (uid, title_id, ep_id, ts),
                        )
                tot_ep_row = self.db.fetchone(conn, "SELECT COUNT(*) AS cnt FROM episodes WHERE title_id = ?", (title_id,))
                watched_ep_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS cnt FROM watch_progress WHERE user_id = ? AND title_id = ? AND watched = 1",
                    (uid, title_id),
                )
                tot_eps = int(tot_ep_row["cnt"]) if tot_ep_row else 0
                watched_eps = int(watched_ep_row["cnt"]) if watched_ep_row else 0
                if tot_eps > 0:
                    completion_pct = round((watched_eps / tot_eps) * 100.0, 1)
                    if watched_eps >= tot_eps or complete_event:
                        should_complete = True
                elif complete_event:
                    completion_pct = 100.0
                    should_complete = True

            session_id = self.db.insert_returning_id(
                conn,
                """
                INSERT INTO watch_sessions (
                    user_id, title_id, viewing_event_id, watched_at, started_at, ended_at,
                    actual_minutes_watched, actual_seconds_watched, episode_ids_json, episodes_watched_count,
                    completion_percentage, is_partial, is_historical_import, notes, source, dedupe_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    title_id,
                    event_id,
                    ts,
                    started_at,
                    ended_at,
                    actual_minutes_watched,
                    actual_seconds_watched,
                    json.dumps(episode_ids),
                    len(episode_ids),
                    completion_pct,
                    1 if is_partial else 0,
                    1 if is_historical_import else 0,
                    notes,
                    source,
                    dedupe_hash,
                ),
            )

            new_event_status = "completed" if should_complete else "in_progress"
            completed_ts = ts if should_complete else None
            self.db.execute(
                conn,
                "UPDATE viewing_events SET total_actual_minutes = ?, total_actual_seconds = ?, completion_percentage = ?, status = ?, completed_at = COALESCE(?, completed_at) WHERE id = ?",
                (new_total_minutes, new_total_seconds, completion_pct, new_event_status, completed_ts, event_id),
            )

            new_lib_status = "watched" if should_complete else "watching"
            if not is_historical_import:
                self.db.execute(
                    conn,
                    "INSERT INTO library_items (user_id, title_id, status) VALUES (?, ?, ?) "
                    "ON CONFLICT(user_id, title_id) DO UPDATE SET status = excluded.status, updated_at = datetime('now')",
                    (uid, title_id, new_lib_status),
                )
            else:
                self.db.execute(
                    conn,
                    "INSERT OR IGNORE INTO library_items (user_id, title_id, status) VALUES (?, ?, ?)",
                    (uid, title_id, new_lib_status),
                )

            rewatch_record = None
            if should_complete and not is_historical_import:
                rewatch_record = self.rewatch_manager.finalize_event_rewatch_if_applicable(
                    conn, uid, title_id, event_id, scope_type="title", completed_at=ts, notes=notes
                )

            session_row = self.db.fetchone(conn, "SELECT * FROM watch_sessions WHERE id = ?", (session_id,))
            event_row = self.db.fetchone(conn, "SELECT * FROM viewing_events WHERE id = ?", (event_id,))
            logger.info(
                "[ORBIT:HISTORY] record_session committed title_id=%s event_id=%s session_id=%s",
                title_id,
                event_id,
                session_id,
            )

        return {
            "status": "recorded",
            "session": session_row,
            "viewing_event": event_row,
            "rewatch_record": rewatch_record,
        }

    def update_session(self, session_id: int, updates: dict[str, Any], user_id: int | None = None) -> dict[str, Any]:
        """Edit an existing session. NEVER creates a rewatch or duplicates a viewing event."""
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            sess = self.db.fetchone(
                conn, "SELECT * FROM watch_sessions WHERE id = ? AND user_id = ?", (session_id, uid)
            )
            if not sess:
                raise ValueError(f"Watch session {session_id} not found")
            for field in ("watched_at", "actual_minutes_watched", "notes", "is_partial"):
                if field in updates and updates[field] is not None:
                    val = int(updates[field]) if isinstance(updates[field], bool) else updates[field]
                    self.db.execute(conn, f"UPDATE watch_sessions SET {field} = ? WHERE id = ?", (val, session_id))
            if sess.get("viewing_event_id"):
                tot = self.db.fetchone(
                    conn,
                    "SELECT COALESCE(SUM(actual_minutes_watched), 0) AS s FROM watch_sessions WHERE viewing_event_id = ?",
                    (sess["viewing_event_id"],),
                )
                self.db.execute(
                    conn,
                    "UPDATE viewing_events SET total_actual_minutes = ? WHERE id = ?",
                    (int(tot["s"]) if tot else 0, sess["viewing_event_id"]),
                )
            updated = self.db.fetchone(conn, "SELECT * FROM watch_sessions WHERE id = ?", (session_id,))
        return updated or {}

    def toggle_episode(
        self, episode_id: int, watched: bool = True, actual_minutes: int | None = None, rewatch: bool = False, notes: str | None = None, user_id: int | None = None
    ) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            ep = self.db.fetchone(conn, "SELECT * FROM episodes WHERE id = ?", (episode_id,))
            if not ep:
                raise ValueError(f"Episode {episode_id} not found")
            title_id = int(ep["title_id"])

            if not watched:
                self.db.execute(
                    conn,
                    "UPDATE watch_progress SET watched = 0, updated_at = datetime('now') WHERE user_id = ? AND episode_id = ?",
                    (uid, episode_id),
                )
                return {"episode_id": episode_id, "watched": False}

            wp = self.db.fetchone(
                conn, "SELECT * FROM watch_progress WHERE user_id = ? AND episode_id = ?", (uid, episode_id)
            )
            if wp and wp["watched"] and not rewatch:
                if notes is not None:
                    self.db.execute(conn, "UPDATE watch_progress SET notes = ? WHERE id = ?", (notes, wp["id"]))
                return {"episode_id": episode_id, "watched": True, "already_watched": True, "repeat_count": wp["repeat_count"]}

        return self.record_session(
            title_id=title_id,
            actual_minutes_watched=actual_minutes if actual_minutes is not None else ep.get("runtime_minutes"),
            episode_ids=[episode_id],
            notes=notes,
            source="episode_toggle",
            user_id=user_id,
        )

    def mark_season_watched(self, title_id: int, season_number: int, user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            eps = self.db.fetchall(
                conn,
                "SELECT id, runtime_minutes FROM episodes WHERE title_id = ? AND season_number = ? ORDER BY episode_number ASC",
                (title_id, season_number),
            )
        if not eps:
            raise ValueError(f"Season {season_number} not found for title {title_id}")
        ep_ids = [int(e["id"]) for e in eps]
        total_rt = sum(int(e["runtime_minutes"] or 0) for e in eps)
        return self.record_session(
            title_id=title_id,
            actual_minutes_watched=total_rt,
            episode_ids=ep_ids,
            notes=f"Marked Season {season_number} watched ({len(ep_ids)} episodes)",
            source="season_bulk",
            user_id=user_id,
        )

    def parse_and_execute_natural_command(self, command: str, confirm_rewatch: bool = False, user_id: int | None = None) -> dict[str, Any]:
        text = command.strip().rstrip(".!?")
        lower = text.lower()
        now = datetime.now(timezone.utc)
        watched_dt = now
        if "yesterday" in lower or "last night" in lower:
            watched_dt = now - timedelta(days=1)

        is_rewatch_cmd = "rewatch" in lower or "watched again" in lower
        minutes_match = re.search(r"(\d+)\s*(?:minutes|minute|mins|min)\s+of\s+(.+?)(?:\s+(?:today|yesterday|last night))?$", text, re.I)
        if minutes_match:
            mins = int(minutes_match.group(1))
            title_query = minutes_match.group(2).strip(" .!?")
            res = self.resolver.resolve_single_local(title_query)
            if res["status"] != "resolved":
                return {"status": res["status"], "query": title_query, "candidates": res["candidates"]}
            return self.record_session(
                title_id=res["title"]["id"],
                watched_at=watched_dt.isoformat(),
                actual_minutes_watched=mins,
                is_partial=True,
                confirm_rewatch=confirm_rewatch or is_rewatch_cmd,
                notes=text,
                source="natural_command",
                user_id=user_id,
            )

        ep_list_match = re.search(
            r"episodes?\s+([\d,\s]+(?:and\s+\d+)?)\s+of\s+(.+?)(?:\s+(?:today|yesterday|last night))?$",
            text,
            re.I,
        )
        if ep_list_match:
            ep_nums = [int(n) for n in re.findall(r"\d+", ep_list_match.group(1))]
            title_query = ep_list_match.group(2).strip(" .!?")
            res = self.resolver.resolve_single_local(title_query)
            if res["status"] != "resolved":
                return {"status": res["status"], "query": title_query, "candidates": res["candidates"]}
            tid = res["title"]["id"]
            with self.db.transaction() as conn:
                placeholders = ",".join("?" for _ in ep_nums)
                eps = self.db.fetchall(
                    conn,
                    f"SELECT id FROM episodes WHERE title_id = ? AND episode_number IN ({placeholders}) ORDER BY season_number ASC, episode_number ASC",
                    tuple([tid] + ep_nums),
                )
            return self.record_session(
                title_id=tid,
                watched_at=watched_dt.isoformat(),
                episode_ids=[int(e["id"]) for e in eps],
                confirm_rewatch=confirm_rewatch or is_rewatch_cmd,
                notes=text,
                source="natural_command",
                user_id=user_id,
            )

        ep_count_match = re.search(
            r"(?:watched|finished)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+episodes?\s+of\s+(.+?)(?:\s+(?:today|yesterday|last night))?$",
            text,
            re.I,
        )
        if ep_count_match:
            raw_n = ep_count_match.group(1).lower()
            count = int(raw_n) if raw_n.isdigit() else WORD_NUMBERS.get(raw_n, 1)
            title_query = ep_count_match.group(2).strip(" .!?")
            res = self.resolver.resolve_single_local(title_query)
            if res["status"] != "resolved":
                return {"status": res["status"], "query": title_query, "candidates": res["candidates"]}
            tid = res["title"]["id"]
            with self.db.transaction() as conn:
                uid = user_id or self.db.get_default_user_id(conn)
                next_eps = self.db.fetchall(
                    conn,
                    """
                    SELECT e.id FROM episodes e
                    LEFT JOIN watch_progress wp ON wp.episode_id = e.id AND wp.user_id = ?
                    WHERE e.title_id = ? AND COALESCE(wp.watched, 0) = 0
                    ORDER BY e.season_number ASC, e.episode_number ASC
                    LIMIT ?
                    """,
                    (uid, tid, count),
                )
            return self.record_session(
                title_id=tid,
                watched_at=watched_dt.isoformat(),
                episode_ids=[int(e["id"]) for e in next_eps],
                confirm_rewatch=confirm_rewatch or is_rewatch_cmd,
                notes=text,
                source="natural_command",
                user_id=user_id,
            )

        gen_match = re.search(
            r"(?:i\s+)?(?:rewatched|watched|finished)\s+(.+?)(?:\s+(?:today|yesterday|last night))?$",
            text,
            re.I,
        )
        if gen_match:
            title_query = gen_match.group(1).strip(" .!?")
            res = self.resolver.resolve_single_local(title_query)
            if res["status"] != "resolved":
                return {"status": res["status"], "query": title_query, "candidates": res["candidates"]}
            return self.record_session(
                title_id=res["title"]["id"],
                watched_at=watched_dt.isoformat(),
                complete_event=True,
                confirm_rewatch=confirm_rewatch or is_rewatch_cmd,
                notes=text,
                source="natural_command",
                user_id=user_id,
            )

        return {"status": "unparsed", "message": "Could not parse viewing command."}

    def list_history(
        self,
        title_id: int | None = None,
        year: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 100,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            where = ["ws.user_id = ?"]
            params: list[Any] = [uid]
            if title_id:
                where.append("ws.title_id = ?")
                params.append(title_id)
            if year:
                where.append("substr(ws.watched_at, 1, 4) = ?")
                params.append(str(year))
            if date_from:
                where.append("ws.watched_at >= ?")
                params.append(date_from)
            if date_to:
                where.append("ws.watched_at <= ?")
                params.append(date_to)
            rows = self.db.fetchall(
                conn,
                f"""
                SELECT ws.*, t.title, t.media_type, t.release_year, t.poster_url,
                       ve.is_rewatch, ve.rewatch_number, ve.status AS event_status
                FROM watch_sessions ws
                JOIN titles t ON t.id = ws.title_id
                LEFT JOIN viewing_events ve ON ve.id = ws.viewing_event_id
                WHERE {' AND '.join(where)}
                ORDER BY ws.watched_at DESC, ws.id DESC
                LIMIT ?
                """,
                tuple(params + [limit]),
            )
            for r in rows:
                r["episode_ids"] = json_loads_safe(r.get("episode_ids_json"), [])
                r["is_partial"] = bool(r.get("is_partial"))
                r["is_rewatch"] = bool(r.get("is_rewatch"))
        return rows
