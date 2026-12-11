"""ExcelReportGenerator: Multi-sheet XLSX workbook export for ORBIT."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app.config import Settings
from app.db.database import DatabaseManager
from app.services.watching_time_engine import WatchingTimeEngine


class ExcelReportGenerator:
    def __init__(self, db: DatabaseManager, settings: Settings, watching_time: WatchingTimeEngine):
        self.db = db
        self.settings = settings
        self.watching_time = watching_time
        self.settings.exports_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _style_header(ws: Any) -> None:
        fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        font = Font(color="38BDF8", bold=True)
        for cell in ws[1]:
            cell.fill = fill
            cell.font = font

    def generate_excel(self, user_id: int | None = None) -> dict[str, Any]:
        wb = Workbook()
        # Remove default sheet after creating named sheets
        default_ws = wb.active

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            titles = self.db.fetchall(
                conn,
                """
                SELECT t.*, li.status, li.is_favorite, li.in_watchlist, li.in_pending, li.added_at, rr.rating
                FROM titles t
                JOIN library_items li ON li.title_id = t.id AND li.user_id = ?
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = ?
                ORDER BY t.title ASC
                """,
                (uid, uid),
            )
            seasons = self.db.fetchall(
                conn,
                """
                SELECT s.*, t.title AS series_title, t.media_type
                FROM seasons s
                JOIN titles t ON t.id = s.title_id
                ORDER BY t.title ASC, s.season_number ASC
                """,
            )
            episodes = self.db.fetchall(
                conn,
                """
                SELECT e.*, t.title AS series_title, COALESCE(wp.watched, 0) AS watched
                FROM episodes e
                JOIN titles t ON t.id = e.title_id
                LEFT JOIN watch_progress wp ON wp.episode_id = e.id AND wp.user_id = ?
                ORDER BY t.title ASC, e.season_number ASC, e.episode_number ASC
                """,
                (uid,),
            )
            sessions = self.db.fetchall(
                conn,
                """
                SELECT ws.*, t.title, t.media_type, COALESCE(ve.is_rewatch, 0) AS is_rewatch
                FROM watch_sessions ws
                JOIN titles t ON t.id = ws.title_id
                LEFT JOIN viewing_events ve ON ve.id = ws.viewing_event_id
                WHERE ws.user_id = ?
                ORDER BY ws.watched_at DESC
                """,
                (uid,),
            )

        def write_titles_sheet(name: str, rows: list[dict[str, Any]]) -> None:
            ws = wb.create_sheet(title=name)
            ws.append(["ID", "Title", "Type", "Year", "Runtime (sec)", "Status", "Rating", "Favorite", "Watchlist", "Pending", "Added At"])
            for r in rows:
                rt_sec = r.get("official_runtime_seconds") or ((r.get("official_runtime_minutes") or 0) * 60)
                ws.append([
                    r["id"], r["title"], r["media_type"], r.get("release_year"), rt_sec,
                    r["status"], r.get("rating"), bool(r.get("is_favorite")),
                    bool(r.get("in_watchlist")), bool(r.get("in_pending")), r.get("added_at"),
                ])
            self._style_header(ws)

        write_titles_sheet("Movies", [t for t in titles if t["media_type"] == "movie"])
        write_titles_sheet("Web Series", [t for t in titles if t["media_type"] == "series"])
        write_titles_sheet("TV Shows", [t for t in titles if t["media_type"] in ("series", "anime")])

        ws_seasons = wb.create_sheet(title="Seasons")
        ws_seasons.append(["Season ID", "Series", "Season #", "Name", "Episodes", "Watch Status", "Air Date"])
        for s in seasons:
            ws_seasons.append([s["id"], s["series_title"], s["season_number"], s.get("name"), s.get("episode_count"), s.get("watch_status"), s.get("air_date")])
        self._style_header(ws_seasons)

        ws_eps = wb.create_sheet(title="Episodes")
        ws_eps.append(["Episode ID", "Series", "Season #", "Episode #", "Name", "Runtime (sec)", "Watched", "Air Date"])
        for e in episodes:
            rt_sec = e.get("runtime_seconds") or ((e.get("runtime_minutes") or 0) * 60)
            ws_eps.append([e["id"], e["series_title"], e["season_number"], e["episode_number"], e["name"], rt_sec, bool(e.get("watched")), e.get("air_date")])
        self._style_header(ws_eps)

        ws_sess = wb.create_sheet(title="Viewing Sessions")
        ws_sess.append(["Session ID", "Title", "Media Type", "Watched At", "Duration (sec)", "Rewatch", "Source", "Notes"])
        for s in sessions:
            secs = int(s.get("actual_seconds_watched") or 0) or (int(s.get("actual_minutes_watched") or 0) * 60)
            ws_sess.append([s["id"], s["title"], s["media_type"], s["watched_at"], secs, bool(s.get("is_rewatch")), s.get("source"), s.get("notes")])
        self._style_header(ws_sess)

        write_titles_sheet("Watchlist", [t for t in titles if t.get("in_watchlist") or t["status"] == "watchlist"])
        write_titles_sheet("Pending", [t for t in titles if t.get("in_pending") or t["status"] == "pending"])

        wt = self.watching_time.get_summary(user_id=user_id)
        ws_ana = wb.create_sheet(title="Analytics")
        ws_ana.append(["Metric", "Seconds", "Hours"])
        for label, sec in (
            ("Movies First-Watch", wt["movies"]["first_watch_seconds"]),
            ("Movies Rewatch", wt["movies"]["rewatch_seconds"]),
            ("Movies Total", wt["movies"]["total_seconds"]),
            ("Series & TV First-Watch", wt["series_and_tv"]["first_watch_seconds"]),
            ("Series & TV Rewatch", wt["series_and_tv"]["rewatch_seconds"]),
            ("Series & TV Total", wt["series_and_tv"]["total_seconds"]),
            ("Overall Entertainment Total", wt["overall"]["overall_entertainment_seconds"]),
        ):
            ws_ana.append([label, sec, round(sec / 3600.0, 2)])
        self._style_header(ws_ana)

        wb.remove(default_ws)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"orbit_export_{stamp}.xlsx"
        out_path = self.settings.exports_dir / filename
        wb.save(str(out_path))
        return {
            "filename": filename,
            "file_path": str(out_path),
            "file_size_bytes": out_path.stat().st_size,
            "download_url": f"/api/reports/excel/download/{filename}",
        }
