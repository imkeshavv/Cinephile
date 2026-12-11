"""PDFReportGenerator: Real ReportLab PDF cinema reports (A4/Letter, cover page, page numbers, watched-only filtering)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import Settings
from app.db.database import DatabaseManager


class PDFReportGenerator:
    def __init__(self, db: DatabaseManager, settings: Settings):
        self.db = db
        self.settings = settings
        self.settings.exports_dir.mkdir(parents=True, exist_ok=True)

    def _draw_footer(self, canvas: Any, doc: Any, export_date: str) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        canvas.drawString(18 * mm, 12 * mm, f"Cinephile OS Cinema Report  |  Exported {export_date}")
        canvas.drawRightString(doc.pagesize[0] - 18 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    def generate_report(
        self,
        report_type: str = "watched_movies",
        title: str | None = None,
        page_size: str = "A4",
        year: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        include_posters: bool = False,
        include_ratings: bool = True,
        include_reviews: bool = False,
        include_private_notes: bool = False,
        include_episode_details: bool = False,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        export_dt = datetime.now(timezone.utc)
        export_date_str = export_dt.strftime("%Y-%m-%d %H:%M UTC")
        ps = LETTER if page_size.lower() == "letter" else A4
        report_title = title or f"Cinephile OS — {report_type.replace('_', ' ').title()}"

        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            user = self.db.fetchone(conn, "SELECT display_name FROM users WHERE id = ?", (uid,))
            owner_name = user["display_name"] if user else "Cinephile"

            watched_only = report_type in ("watched_movies", "watched_series", "complete_history", "detailed_history")
            media_filter = None
            if report_type in ("watched_movies", "favorite_movies"):
                media_filter = "movie"
            elif report_type in ("watched_series", "favorite_series"):
                media_filter = "series"
            favorite_only = report_type in ("favorite_movies", "favorite_series")

            where = ["li.user_id = ?"]
            params: list[Any] = [uid]
            if watched_only:
                where.append(
                    "(li.status = 'watched' OR EXISTS (SELECT 1 FROM viewing_events ve WHERE ve.user_id = ? AND ve.title_id = t.id AND ve.status = 'completed'))"
                )
                params.append(uid)
            if media_filter:
                where.append("t.media_type = ?")
                params.append(media_filter)
            if favorite_only:
                where.append("li.is_favorite = 1")
            if year:
                where.append(
                    "(EXISTS (SELECT 1 FROM watch_sessions ws WHERE ws.user_id = ? AND ws.title_id = t.id AND substr(ws.watched_at, 1, 4) = ?) "
                    "OR t.release_year = ?)"
                )
                params.extend([uid, str(year), year])
            if date_from:
                where.append(
                    "EXISTS (SELECT 1 FROM watch_sessions ws WHERE ws.user_id = ? AND ws.title_id = t.id AND ws.watched_at >= ?)"
                )
                params.extend([uid, date_from])
            if date_to:
                where.append(
                    "EXISTS (SELECT 1 FROM watch_sessions ws WHERE ws.user_id = ? AND ws.title_id = t.id AND ws.watched_at <= ?)"
                )
                params.extend([uid, date_to])

            rows = self.db.fetchall(
                conn,
                f"""
                SELECT t.*, li.status, li.is_favorite, rr.rating, rr.review_text, rr.private_notes
                FROM titles t
                JOIN library_items li ON li.title_id = t.id
                LEFT JOIN ratings_reviews rr ON rr.title_id = t.id AND rr.user_id = li.user_id
                WHERE {' AND '.join(where)}
                ORDER BY t.title ASC
                """,
                tuple(params),
            )

            enriched = []
            for r in rows:
                tid = r["id"]
                sess_stats = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS sessions, COALESCE(SUM(actual_minutes_watched), 0) AS mins, MAX(watched_at) AS last_w "
                    "FROM watch_sessions WHERE user_id = ? AND title_id = ?",
                    (uid, tid),
                )
                rw_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS cnt FROM rewatch_records WHERE user_id = ? AND title_id = ? AND scope_type = 'title'",
                    (uid, tid),
                )
                ep_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS watched_eps FROM watch_progress WHERE user_id = ? AND title_id = ? AND watched = 1",
                    (uid, tid),
                )
                tot_s_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS cnt FROM seasons WHERE title_id = ? AND season_number > 0",
                    (tid,),
                )
                tot_ep_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(*) AS cnt FROM episodes WHERE title_id = ?",
                    (tid,),
                )
                s_row = self.db.fetchone(
                    conn,
                    "SELECT COUNT(DISTINCT e.season_number) AS seasons_w FROM watch_progress wp JOIN episodes e ON e.id = wp.episode_id WHERE wp.user_id = ? AND wp.title_id = ? AND wp.watched = 1",
                    (uid, tid),
                )
                r["session_count"] = int(sess_stats["sessions"]) if sess_stats else 0
                r["actual_minutes"] = int(sess_stats["mins"]) if sess_stats else 0
                r["last_watched"] = (sess_stats["last_w"] or "")[:10] if sess_stats else ""
                r["rewatch_count"] = int(rw_row["cnt"]) if rw_row else 0
                r["episodes_watched"] = int(ep_row["watched_eps"]) if ep_row else 0
                r["seasons_watched"] = int(s_row["seasons_w"]) if s_row else 0
                r["total_seasons"] = int(tot_s_row["cnt"]) if tot_s_row else 0
                r["total_episodes"] = int(tot_ep_row["cnt"]) if tot_ep_row else 0
                enriched.append(r)

            filename = f"cinephile_{report_type}_{export_dt.strftime('%Y%m%d_%H%M%S')}.pdf"
            file_path = self.settings.exports_dir / filename

            doc = SimpleDocTemplate(
                str(file_path),
                pagesize=ps,
                leftMargin=18 * mm,
                rightMargin=18 * mm,
                topMargin=18 * mm,
                bottomMargin=20 * mm,
                title=report_title,
                author="Cinephile OS",
            )
            styles = getSampleStyleSheet()
            cover_title = ParagraphStyle(
                "CoverTitle",
                parent=styles["Title"],
                fontName="Helvetica-Bold",
                fontSize=24,
                textColor=colors.HexColor("#171a1d"),
                spaceAfter=10,
            )
            subtitle_style = ParagraphStyle(
                "Subtitle",
                parent=styles["Normal"],
                fontSize=11,
                textColor=colors.HexColor("#4b5563"),
                spaceAfter=6,
            )
            heading_style = ParagraphStyle(
                "SectionHeading",
                parent=styles["Heading2"],
                fontName="Helvetica-Bold",
                fontSize=13,
                textColor=colors.HexColor("#171a1d"),
                spaceBefore=10,
                spaceAfter=6,
            )
            cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=8.5, leading=11)

            story: list[Any] = [
                Spacer(1, 35 * mm),
                Paragraph("CINEPHILE OS", ParagraphStyle("Brand", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11, textColor=colors.HexColor("#7c3aed"))),
                Spacer(1, 4 * mm),
                Paragraph(report_title, cover_title),
                Paragraph(f"Prepared for: {owner_name}", subtitle_style),
                Paragraph(f"Export Date: {export_date_str}  |  Page Size: {page_size.upper()}", subtitle_style),
                Paragraph(f"Included Titles: {len(enriched)}  |  Watched-Only Filter: {'Active' if watched_only else 'All Matching'}", subtitle_style),
                Paragraph(
                    f"Total Actual Viewing Hours: {round(sum(r['actual_minutes'] for r in enriched) / 60.0, 1)} hrs  |  "
                    f"Total Viewing Sessions: {sum(r['session_count'] for r in enriched)}",
                    subtitle_style,
                ),
                PageBreak(),
                Paragraph("Cinema Ledger", heading_style),
            ]

            if not enriched:
                story.append(Paragraph("No titles matched the selected report filters.", styles["Normal"]))
            else:
                is_series_report = report_type in ("watched_series", "favorite_series")
                if is_series_report:
                    headers = ["Series", "Year", "Total Seasons", "Total Episodes", "Series Status", "Watched Status", "Sessions"]
                else:
                    headers = ["Title", "Type", "Year", "Details (Runtime / Seasons)", "Watched Status", "Sessions", "Last Watched"]
                    if include_ratings:
                        headers.append("Rating")

                table_data: list[list[Any]] = [headers]
                for r in enriched:
                    if is_series_report:
                        table_data.append(
                            [
                                Paragraph(xml_escape(str(r["title"])), cell_style),
                                str(r.get("release_year") or "-"),
                                f"Total Seasons: {r['total_seasons']}",
                                f"Total Episodes: {r['total_episodes']}",
                                xml_escape(str(r.get("series_status") or "Unknown")),
                                xml_escape(str(r["status"])),
                                str(r["session_count"]),
                            ]
                        )
                    else:
                        if r["media_type"] == "movie":
                            rt_m = r.get("official_runtime_minutes")
                            details_txt = f"Runtime: {rt_m} minutes" if rt_m else "Runtime: Unknown"
                        else:
                            details_txt = f"Total Seasons: {r['total_seasons']} | Total Episodes: {r['total_episodes']} | Status: {r.get('series_status') or 'Unknown'}"
                        row_vals: list[Any] = [
                            Paragraph(xml_escape(str(r["title"])), cell_style),
                            r["media_type"].title(),
                            str(r.get("release_year") or "-"),
                            Paragraph(xml_escape(details_txt), cell_style),
                            xml_escape(str(r["status"])),
                            str(r["session_count"]),
                            r["last_watched"] or "-",
                        ]
                        if include_ratings:
                            row_vals.append(f"{r['rating']}/10" if r.get("rating") is not None else "-")
                        table_data.append(row_vals)

                col_widths = [44*mm, 14*mm, 14*mm, 42*mm, 20*mm, 16*mm, 20*mm, 14*mm][:len(headers)]
                tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
                tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#171a1d")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                            ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 5),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(tbl)

                if include_reviews or include_private_notes:
                    story.append(Spacer(1, 8 * mm))
                    story.append(Paragraph("Reviews & Notes", heading_style))
                    for r in enriched:
                        if include_reviews and r.get("review_text"):
                            story.append(Paragraph(f"<b>{xml_escape(str(r['title']))}</b>: {xml_escape(str(r['review_text']))}", cell_style))
                            story.append(Spacer(1, 2 * mm))
                        if include_private_notes and r.get("private_notes"):
                            story.append(Paragraph(f"<i>Private Note ({xml_escape(str(r['title']))})</i>: {xml_escape(str(r['private_notes']))}", cell_style))
                            story.append(Spacer(1, 2 * mm))

                # Season-by-season breakdown only when explicitly requested via include_episode_details
                series_ids = [r["id"] for r in enriched if r["media_type"] != "movie"]
                if series_ids and include_episode_details:
                    placeholders = ",".join("?" for _ in series_ids)
                    s_rows = self.db.fetchall(
                        conn,
                        f"SELECT s.season_number, s.name, s.watch_status, s.episode_count, t.title AS series_title "
                        f"FROM seasons s JOIN titles t ON t.id = s.title_id "
                        f"WHERE s.title_id IN ({placeholders}) ORDER BY t.title ASC, s.season_number ASC",
                        tuple(series_ids),
                    )
                    if s_rows:
                        story.append(Spacer(1, 8 * mm))
                        story.append(Paragraph("Season Breakdown (Watched / Pending / Upcoming)", heading_style))
                        s_table_data = [["Series", "Season", "Episodes", "Status"]]
                        for sr in s_rows:
                            s_table_data.append([
                                Paragraph(xml_escape(str(sr["series_title"])), cell_style),
                                Paragraph(xml_escape(str(sr.get("name") or f"Season {sr['season_number']}")), cell_style),
                                str(sr.get("episode_count") or 0),
                                xml_escape(str(sr.get("watch_status") or "plan_to_watch")),
                            ])
                        s_tbl = Table(s_table_data, colWidths=[64*mm, 52*mm, 24*mm, 34*mm], repeatRows=1)
                        s_tbl.setStyle(TableStyle([
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                        ]))
                        story.append(s_tbl)

                # Genre Analytics Summary
                g_rows = self.db.fetchall(
                    conn,
                    """
                    SELECT g.name AS genre, COUNT(*) AS cnt
                    FROM genres g
                    JOIN title_genres tg ON tg.genre_id = g.id
                    JOIN library_items li ON li.title_id = tg.title_id AND li.user_id = ?
                    GROUP BY g.name ORDER BY cnt DESC LIMIT 12
                    """,
                    (uid,),
                )
                if g_rows:
                    story.append(Spacer(1, 8 * mm))
                    story.append(Paragraph("Genre Analytics", heading_style))
                    g_table = [["Genre", "Titles"]] + [[xml_escape(g["genre"]), str(g["cnt"])] for g in g_rows]
                    g_tbl = Table(g_table, colWidths=[90*mm, 40*mm], repeatRows=1)
                    g_tbl.setStyle(TableStyle([
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                    ]))
                    story.append(g_tbl)

            doc.build(
                story,
                onFirstPage=lambda c, d: self._draw_footer(c, d, export_date_str),
                onLaterPages=lambda c, d: self._draw_footer(c, d, export_date_str),
            )

            size_bytes = file_path.stat().st_size
            filters_meta = {"year": year, "date_from": date_from, "date_to": date_to}
            options_meta = {
                "include_posters": include_posters,
                "include_ratings": include_ratings,
                "include_reviews": include_reviews,
                "include_private_notes": include_private_notes,
                "include_episode_details": include_episode_details,
            }
            cur = self.db.execute(
                conn,
                """
                INSERT INTO pdf_exports (user_id, report_type, title, file_path, page_size, filters_json, options_json, item_count, file_size_bytes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid, report_type, report_title, str(file_path), page_size.upper(),
                    json.dumps(filters_meta), json.dumps(options_meta), len(enriched), size_bytes,
                ),
            )
            export_id = int(cur.lastrowid)
            record = self.db.fetchone(conn, "SELECT * FROM pdf_exports WHERE id = ?", (export_id,))

        return {
            "export_id": export_id,
            "report_type": report_type,
            "title": report_title,
            "filename": filename,
            "file_path": str(file_path),
            "page_size": page_size.upper(),
            "item_count": len(enriched),
            "file_size_bytes": size_bytes,
            "download_url": f"/api/reports/{export_id}/download",
            "record": record,
        }

    def list_exports(self, user_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            return self.db.fetchall(
                conn, "SELECT * FROM pdf_exports WHERE user_id = ? ORDER BY created_at DESC", (uid,)
            )

    def get_export_path(self, export_id: int, user_id: int | None = None) -> Path:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            row = self.db.fetchone(
                conn, "SELECT file_path FROM pdf_exports WHERE id = ? AND user_id = ?", (export_id, uid)
            )
        if not row:
            raise ValueError(f"PDF export {export_id} not found")
        path = Path(row["file_path"]).resolve()
        if not str(path).startswith(str(self.settings.exports_dir.resolve())):
            raise PermissionError("Invalid export path outside protected exports directory")
        if not path.exists():
            raise FileNotFoundError("PDF file no longer exists on disk")
        return path
