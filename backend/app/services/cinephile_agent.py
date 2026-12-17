"""CinephileAgent: Project-scoped AI agent with structured tool calling, confirmation gates, memory & voice."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger("orbit.agent")

from app.config import Settings
from app.db.database import DatabaseManager, json_loads_safe
from app.services.agent_permission_manager import AgentPermissionManager
from app.services.analytics_service import AnalyticsService
from app.services.backup_service import BackupService
from app.services.command_router_service import CommandRouterService
from app.services.franchise_recognition_service import FranchiseRecognitionService
from app.services.history_manager import HistoryManager
from app.services.import_orchestrator import ImportOrchestrator
from app.services.intent_detection_service import IntentDetectionService
from app.services.library_manager import LibraryManager
from app.services.pdf_report_generator import PDFReportGenerator
from app.services.recommendation_engine import RecommendationEngine
from app.services.rewatch_manager import RewatchManager
from app.services.runtime_calculator import RuntimeCalculator
from app.services.taste_analyzer import TasteAnalyzer
from app.services.title_resolver import TitleResolver


class CinephileAgent:
    """Central AI operating layer connected directly to all Cinephile OS domain services."""

    TOOL_DEFINITIONS = [
        {
            "type": "function",
            "function": {
                "name": "search_library",
                "description": "Search movies, web series, TV shows, or anime in the user's library.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Title or director search query"},
                        "media_type": {"type": "string", "enum": ["movie", "series", "anime"]},
                        "status": {"type": "string", "enum": ["watched", "watching", "watchlist", "pending", "plan_to_watch", "dropped", "on_hold"]},
                        "year": {"type": "integer"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "add_or_import_title",
                "description": "Search TMDB and add a movie, web series, TV show, or anime to the library, watchlist, or pending.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "media_type": {"type": "string", "enum": ["movie", "series", "anime"]},
                        "in_watchlist": {"type": "boolean"},
                        "in_pending": {"type": "boolean"},
                        "seasons_for_watchlist": {"type": "integer", "description": "If user only wants first N seasons in watchlist and rest pending"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "record_viewing",
                "description": "Log a viewing session or rewatch for a movie or series.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "confirm_rewatch": {"type": "boolean"},
                        "actual_minutes": {"type": "integer"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_watching_statistics",
                "description": "Get real watching time (seconds/hours), movie & series counts, and rewatch stats.",
                "parameters": {
                    "type": "object",
                    "properties": {"year": {"type": "integer"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "analyze_genres_and_taste",
                "description": "Analyze Cinema DNA, favorite genres, actors, directors, and watching habits.",
                "parameters": {
                    "type": "object",
                    "properties": {"director_name": {"type": "string"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "recommend_titles",
                "description": "Recommend unwatched movies or series based on Cinema DNA and genre/mood.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "genre": {"type": "string"},
                        "media_type": {"type": "string", "enum": ["movie", "series", "anime"]},
                        "limit": {"type": "integer"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "generate_pdf_report",
                "description": "Generate a downloadable PDF entertainment report.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "report_type": {"type": "string", "enum": ["complete_history", "watched_movies", "watched_series", "favorite_movies", "favorite_series"]},
                        "year": {"type": "integer"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "export_excel",
                "description": "Export a multi-sheet Excel (.xlsx) workbook of all movies, series, sessions, and analytics.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "navigate_to_page",
                "description": "Navigate the ORBIT UI to a specific page.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "enum": ["/", "/movies", "/tv", "/anime", "/watchlist", "/pending", "/history", "/statistics", "/recommendations", "/dna", "/reports", "/settings", "/agent"]}
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "lookup_title_info",
                "description": "Look up verified cast (main lead), directors, release year, overview, rating, and library status for any movie or series from local DB + internet metadata.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Movie or series title"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "rate_or_note_title",
                "description": "Set a 0-10 rating or personal note/review on a title in the user's library.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "rating": {"type": "number"},
                        "note": {"type": "string"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "delete_title",
                "description": "Request permanent deletion of a title (always requires Boss confirmation).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "media_type": {"type": "string", "enum": ["movie", "series", "anime"]},
                    },
                    "required": ["query"],
                },
            },
        },
    ]

    ORBIT_SYSTEM_PROMPT = (
        "You are ORBIT, the AI assistant for Cine2 (Cinephile OS), "
        "a personal movie, web-series, TV, and anime library management application. "
        "Address the user respectfully (e.g., 'Boss' for the administrator or by context). "
        "Be accurate, concise, conversational, and helpful. "
        "Detect whether the user is speaking English, Hindi, or Hinglish, and reply naturally in the same language/style. "
        "ACTUAL CINE2 FEATURES (do NOT invent features outside this list): "
        "library management (movies, series, anime), episode & season progress tracking, watchlist & pending queues, "
        "watching-time telemetry, rewatch history, Cinema DNA & recommendations, and PDF/Excel report exports. "
        "CRITICAL ANTI-HALLUCINATION RULES: "
        "1) NEVER invent or guess movies, actors, directors, ratings, release years, plot details, metadata, or library records. "
        "For ANY factual question about a movie or series (main lead, cast, director, rating, plot, or library status), "
        "you MUST call lookup_title_info or search_library first. If found=false or unavailable, clearly state you do not have that information. "
        "2) For recommendations, you MUST call recommend_titles and ONLY suggest unwatched titles returned by the tool. "
        "3) For watching time or library stats, you MUST call get_watching_statistics. "
        "4) NEVER claim an action (add, update, delete, export, mark watched) succeeded unless the backend tool returned success. "
        "Every destructive action (delete_title) requires explicit confirmation."
    )

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings,
        permissions: AgentPermissionManager,
        library: LibraryManager,
        history: HistoryManager,
        rewatch: RewatchManager,
        analytics: AnalyticsService,
        taste: TasteAnalyzer,
        recommender: RecommendationEngine,
        importer: ImportOrchestrator,
        pdf_gen: PDFReportGenerator,
        runtime_calc: RuntimeCalculator,
        resolver: TitleResolver,
        backup: BackupService,
        excel_gen: Any = None,
        watching_time: Any = None,
        voice: Any = None,
        orbit_conv: Any = None,
    ):
        self.db = db
        self.settings = settings
        self.permissions = permissions
        self.library = library
        self.history = history
        self.rewatch = rewatch
        self.analytics = analytics
        self.taste = taste
        self.recommender = recommender
        self.importer = importer
        self.pdf_gen = pdf_gen
        self.runtime_calc = runtime_calc
        self.resolver = resolver
        self.backup = backup
        self.excel_gen = excel_gen
        self.watching_time = watching_time
        self.voice = voice
        self.orbit_conv = orbit_conv
        self._pending_media_actions: dict[int | None, dict[str, Any]] = {}
        self._pending_delete_tokens: dict[int | None, str] = {}
        self._last_discussed_title: dict[int | None, dict[str, Any]] = {}

    @staticmethod
    def _media_type_from_text(text: str) -> str | None:
        low = text.strip().lower()
        if re.search(r"\banime\b", low):
            return "anime"
        if re.search(r"\b(?:tv\s*shows?|web[\s-]*series|series|shows?)\b", low):
            return "series"
        if re.search(r"\b(?:movies?|films?)\b", low):
            return "movie"
        return None

    @staticmethod
    def _clean_media_target(text: str, action: str) -> tuple[str, str | None, bool]:
        """Extract an explicitly spoken media type and title without defaulting to movie."""
        body = re.sub(rf"^{action}\s+", "", text.strip(), flags=re.I)
        watchlist = "watchlist" in body.lower()
        media_pattern = r"(?:web[\s-]*series|tv\s*shows?|series|shows?|movies?|films?|anime)"
        media_type = None
        prefix = re.match(rf"^(?:the\s+)?({media_pattern})\s+", body, flags=re.I)
        if prefix:
            media_type = CinephileAgent._media_type_from_text(prefix.group(1))
            body = body[prefix.end():]
        suffix = re.search(rf"\s+(?:as|to|in|from)\s+(?:(?:the|a|an|my)\s+)?({media_pattern})(?:\s+shows?)?(?:\s+library)?$", body, flags=re.I)
        if suffix:
            media_type = CinephileAgent._media_type_from_text(suffix.group(1)) or media_type
            body = body[:suffix.start()]
        body = re.sub(r"\s+(?:to|from)\s+(?:my\s+)?(?:library|watchlist)$", "", body, flags=re.I)
        body = re.sub(r"^the\s+", "", body, flags=re.I).strip(" .,!?")
        return body, media_type, watchlist

    def _media_type_prompt(self, action: str, title: str) -> tuple[str, dict[str, Any]]:
        matches = [m for m in self.resolver.find_local_matches(title) if m.get("match_confidence", 0) >= 0.72]
        choices: list[dict[str, Any]] = []
        seen: set[tuple[str, str, int | None]] = set()
        for match in matches:
            media_type = match.get("media_type")
            key = (str(match.get("title", "")).lower(), str(media_type), match.get("release_year"))
            if key not in seen:
                choices.append({"title": match.get("title"), "media_type": media_type, "release_year": match.get("release_year")})
                seen.add(key)
        action_word = "add" if action == "add" else "delete"
        if choices:
            options = "; ".join(
                f"{item['title']} ({item['media_type']}{', ' + str(item['release_year']) if item['release_year'] else ''})"
                for item in choices[:5]
            )
            reply = f"I found similar titles: {options}. Which type should I {action_word}: movie, TV/web series, or anime?"
        else:
            reply = f"Should I {action_word} '{title}' as a movie, a TV/web series, or anime?"
        return reply, {"title": title, "choices": choices}

    def _clear_pending_media(self, pending: dict[str, Any]) -> None:
        for key, value in list(self._pending_media_actions.items()):
            if value is pending:
                self._pending_media_actions.pop(key, None)

    def get_status(self, user_id: int | None = None) -> dict[str, Any]:
        """Initialize agent context on app launch and report readiness."""
        dna = self.taste.compute_cinema_dna(user_id=user_id, persist=True)
        stats = self.analytics.get_overview(user_id=user_id)
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            mem_count = self.db.fetchone(conn, "SELECT COUNT(*) AS cnt FROM agent_memory WHERE user_id = ?", (uid,))["cnt"]
        return {
            "status": "ready",
            "scope": "project_scoped_cinephile_os",
            "llm_configured": bool(self.settings.active_ai_api_key),
            "llm_mode": f"{self.settings.ai_provider}:{self.settings.ai_model}"
            if self.settings.active_ai_api_key
            else "deterministic_tool_router",
            "voice_supported": True,
            "tools_available": [t["function"]["name"] for t in self.TOOL_DEFINITIONS],
            "loaded_context": {
                "watched_movies": stats["kpis"]["total_movies_watched"],
                "watched_series": stats["kpis"]["total_series_watched"],
                "dna_watched_count": dna["based_on_watched_count"],
                "memory_entries": int(mem_count),
            },
        }

    def save_memory(self, key: str, value: str, category: str = "preference", user_id: int | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            self.db.execute(
                conn,
                """
                INSERT INTO agent_memory (user_id, memory_key, memory_value, category)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, memory_key) DO UPDATE SET
                    memory_value = excluded.memory_value,
                    category = excluded.category,
                    updated_at = datetime('now')
                """,
                (uid, key, value, category),
            )
            return self.db.fetchone(
                conn, "SELECT * FROM agent_memory WHERE user_id = ? AND memory_key = ?", (uid, key)
            ) or {}

    def list_memory(self, user_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            return self.db.fetchall(conn, "SELECT * FROM agent_memory WHERE user_id = ? ORDER BY updated_at DESC", (uid,))

    def _save_conversation_turn(self, conversation_id: int | None, user_msg: str, assistant_msg: str, user_id: int | None = None) -> int:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            now = datetime.now(timezone.utc).isoformat()
            if conversation_id:
                row = self.db.fetchone(conn, "SELECT * FROM agent_conversations WHERE id = ?", (conversation_id,))
                msgs = json_loads_safe(row["messages_json"], []) if row else []
                msgs.append({"role": "user", "content": user_msg, "timestamp": now})
                msgs.append({"role": "assistant", "content": assistant_msg, "timestamp": now})
                self.db.execute(
                    conn,
                    "UPDATE agent_conversations SET messages_json = ?, updated_at = datetime('now') WHERE id = ?",
                    (json.dumps(msgs), conversation_id),
                )
                return conversation_id
            msgs = [
                {"role": "user", "content": user_msg, "timestamp": now},
                {"role": "assistant", "content": assistant_msg, "timestamp": now},
            ]
            cur = self.db.execute(
                conn,
                "INSERT INTO agent_conversations (user_id, title, messages_json) VALUES (?, ?, ?)",
                (uid, user_msg[:60], json.dumps(msgs)),
            )
            return int(cur.lastrowid)

    def _load_conversation_history(self, conversation_id: int | None, limit: int = 8) -> list[dict[str, str]]:
        if not conversation_id:
            return []
        with self.db.transaction() as conn:
            row = self.db.fetchone(conn, "SELECT messages_json FROM agent_conversations WHERE id = ?", (conversation_id,))
        if not row:
            return []
        msgs = json_loads_safe(row.get("messages_json"), [])
        return [{"role": m["role"], "content": m["content"]} for m in msgs[-limit:] if m.get("role") in ("user", "assistant")]

    def _resolve_ollama_model(self, base_url: str) -> str | None:
        preferred = [self.settings.ollama_model, "qwen3.5:4b", "qwen2.5:3b", "llama3.2:3b", "qwen2.5:1.5b"]
        try:
            resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=1.5)
            if resp.status_code != 200:
                return None
            available = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
            if not available:
                return None
            for cand in preferred:
                if cand in available:
                    return cand
                base_cand = cand.split(":")[0]
                for av in available:
                    if av.startswith(base_cand):
                        return av
            return available[0]
        except httpx.TimeoutException:
            logger.warning("[ORBIT:LLM] Request timed out; falling back to grounded handler.")
            return None
        except Exception as exc:
            logger.warning("[ORBIT:LLM] Error during LLM turn: %s", exc)
            return None

    def _lookup_title_info(self, query: str, user_id: int | None = None) -> dict[str, Any]:
        """Ground factual cast/director/plot answers in local DB + live internet metadata (zero hallucination)."""
        q = query.strip()
        if not q:
            return {"found": False, "query": q}
        local = self.resolver.find_local_matches(q)
        in_lib = False
        lib_status = None
        cast_names: list[str] = []
        dir_names: list[str] = []
        base_info: dict[str, Any] = {}
        if local and float(local[0].get("match_confidence") or 0.0) >= 0.72:
            full = self.library.get_title_detail(local[0]["id"], user_id=user_id)
            if full:
                in_lib = True
                lib_obj = full.get("library") or {}
                lib_status = lib_obj.get("status") or full.get("status")
                credits = full.get("credits", [])
                cast_names = [c["name"] for c in credits if c.get("role_type") == "cast"]
                dir_names = [c["name"] for c in credits if c.get("role_type") == "director"]
                base_info = {
                    "title": full.get("title"),
                    "media_type": full.get("media_type"),
                    "release_year": full.get("release_year"),
                    "overview": full.get("overview"),
                    "external_rating": full.get("external_rating"),
                }

        # Enrich from online metadata if not in library or missing cast/director
        if (not in_lib or (not cast_names and not dir_names)) and self.orbit_conv is not None:
            ident = self.orbit_conv.identifier.identify(q)
            cand = ident.get("selected")
            if not cand and ident.get("candidates"):
                cand = ident["candidates"][0]
            if not cand:
                sp = self.orbit_conv.title_res.resolve_title_spelling(q)
                if sp.get("candidates"):
                    cand = sp["candidates"][0]
            if cand:
                prov = self.orbit_conv.provider_svc
                det = prov.fetch_candidate_details(cand) if prov is not None else self.orbit_conv.researcher.fetch_tmdb_details(cand["external_id"], cand["media_type"])
                d = det.get("data") or cand
                credits = d.get("credits") or []
                if not cast_names:
                    cast_names = [c["name"] for c in credits if c.get("role_type") == "cast"]
                if not dir_names:
                    dir_names = [c["name"] for c in credits if c.get("role_type") == "director"]
                if not base_info:
                    base_info = {
                        "title": d.get("title") or cand.get("title"),
                        "media_type": d.get("media_type") or cand.get("media_type"),
                        "release_year": d.get("release_year") or cand.get("release_year"),
                        "overview": d.get("overview") or cand.get("overview"),
                        "external_rating": d.get("external_rating") or cand.get("external_rating"),
                    }

        if not base_info:
            return {"found": False, "query": q, "in_library": False}
        return {
            "found": True,
            "in_library": in_lib,
            "library_status": lib_status,
            "cast": cast_names,
            "directors": dir_names,
            **base_info,
        }

    def _rate_or_note_title(
        self,
        query: str,
        rating: float | None = None,
        note: str | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Update a title's 0-10 rating or personal note/review in the user's library."""
        res = self.resolver.resolve_single_local(query)
        if res["status"] != "resolved":
            return {"updated": False, "message": f"Boss, I couldn't find '{query}' in your library to update."}
        title = res["title"]
        payload: dict[str, Any] = {}
        if rating is not None:
            payload["rating"] = max(0.0, min(10.0, float(rating)))
        if note is not None:
            payload["review"] = note
        self.library.update_title(title["id"], payload, user_id=user_id)
        parts = []
        if rating is not None:
            parts.append(f"rated {payload['rating']}/10")
        if note is not None:
            parts.append("note saved")
        return {"updated": True, "title": title["title"], "message": f"Updated {title['title']} ({', '.join(parts)}), Boss."}

    def _execute_tool(self, name: str, args: dict[str, Any], conversation_id: int | None, user_id: int | None) -> tuple[dict[str, Any], bool, str | None]:
        """Execute a validated ORBIT backend tool. Never executes raw SQL, Python, or shell."""
        req_conf = False
        conf_tok = None
        if name == "search_library":
            res = self.library.list_library(
                search=args.get("query"),
                media_type=args.get("media_type"),
                status=args.get("status"),
                year=args.get("year"),
                page_size=20,
                user_id=user_id,
            )
            return {"count": res["total"], "items": [{"id": i["id"], "title": i["title"], "media_type": i["media_type"], "year": i.get("release_year"), "status": i["status"]} for i in res["items"][:10]]}, req_conf, conf_tok

        if name == "add_or_import_title":
            q = str(args.get("query", "")).strip()
            mtype = args.get("media_type")
            in_wl = bool(args.get("in_watchlist", False))
            in_pend = bool(args.get("in_pending", False))
            if not mtype:
                prompt, data = self._media_type_prompt("add", q)
                return {"needs_clarification": True, "prompt": prompt, **data}, req_conf, conf_tok
            imp = self.importer.one_command_import(q, media_type=mtype, in_watchlist=in_wl, user_id=user_id)
            if imp.get("status") == "provider_unconfigured":
                created = self.library.create_title(
                    {
                        "media_type": mtype,
                        "title": q,
                        "status": "pending" if in_pend else ("watchlist" if in_wl else "plan_to_watch"),
                        "in_watchlist": in_wl,
                        "in_pending": in_pend,
                        "source_confidence": 0.5,
                    },
                    user_id=user_id,
                )
                return {"status": "added_local_stub", "title": created["title"]}, req_conf, conf_tok
            return imp, req_conf, conf_tok

        if name == "record_viewing":
            q = str(args.get("query", "")).strip()
            res = self.resolver.resolve_single_local(q)
            if res["status"] != "resolved":
                return {"status": res["status"], "candidates": res.get("candidates", [])[:5]}, req_conf, conf_tok
            log_res = self.history.record_session(
                title_id=res["title"]["id"],
                actual_minutes_watched=args.get("actual_minutes"),
                confirm_rewatch=bool(args.get("confirm_rewatch", False)),
                user_id=user_id,
            )
            return log_res, req_conf, conf_tok

        if name == "get_watching_statistics":
            yr = args.get("year")
            overview = self.analytics.get_overview(year=yr, user_id=user_id)
            if self.watching_time:
                overview["watching_time"] = self.watching_time.get_summary(year=yr, user_id=user_id)
            return overview, req_conf, conf_tok

        if name == "analyze_genres_and_taste":
            dname = args.get("director_name")
            if dname:
                return self.taste.explain_director_affinity(str(dname), user_id=user_id), req_conf, conf_tok
            return self.taste.compute_cinema_dna(user_id=user_id), req_conf, conf_tok

        if name == "recommend_titles":
            return self.recommender.generate_recommendations(
                genre_filter=args.get("genre"),
                category=args.get("category"),
                limit=int(args.get("limit") or 5),
                user_id=user_id,
            ), req_conf, conf_tok

        if name == "generate_pdf_report":
            return self.pdf_gen.generate_report(
                report_type=args.get("report_type") or "complete_history",
                year=args.get("year"),
                user_id=user_id,
            ), req_conf, conf_tok

        if name == "export_excel":
            if not self.excel_gen:
                return {"error": "Excel exporter not configured."}, req_conf, conf_tok
            return self.excel_gen.generate_excel(user_id=user_id), req_conf, conf_tok

        if name == "navigate_to_page":
            path = str(args.get("path", "/"))
            if self.voice:
                from app.services.voice_assistant import VoiceEvent
                self.voice.enqueue(VoiceEvent(kind="frontend_command", payload={"name": "navigate", "parameters": {"path": path}}))
            return {"navigated": path}, req_conf, conf_tok

        if name == "lookup_title_info":
            q = str(args.get("query", "")).strip()
            return self._lookup_title_info(q, user_id=user_id), req_conf, conf_tok

        if name == "rate_or_note_title":
            q = str(args.get("query", "")).strip()
            return self._rate_or_note_title(q, rating=args.get("rating"), note=args.get("note"), user_id=user_id), req_conf, conf_tok

        if name == "delete_title":
            q = str(args.get("query", "")).strip()
            mtype = args.get("media_type")
            res = self.resolver.resolve_single_local(q, media_type=mtype, user_id=user_id, library_only=True)
            if res["status"] != "resolved":
                return {"status": res["status"], "candidates": res.get("candidates", [])[:5]}, req_conf, conf_tok
            tid = res["title"]["id"]
            tname = res["title"]["title"]
            logged = self.permissions.log_action(
                action_name="delete_title",
                parameters={"title_id": tid, "title": tname, "media_type": res["title"]["media_type"]},
                affected_records=[{"title_id": tid, "title": tname}],
                status="pending_confirmation",
                result_summary=f"Awaiting Boss confirmation to delete '{tname}' from your library.",
                conversation_id=conversation_id,
                requires_confirmation=True,
                user_id=user_id,
            )
            self._pending_delete_tokens[conversation_id] = logged["confirmation_token"]
            return {"pending_action": logged, "requires_confirmation": True, "confirmation_token": logged["confirmation_token"]}, True, logged["confirmation_token"]

        return {"error": f"Unknown tool: {name}"}, req_conf, conf_tok

    def _try_llm_turn(self, text: str, conversation_id: int | None, user_id: int | None) -> dict[str, Any] | None:
        """Attempt natural-language tool calling via local Ollama (CPU) or configured OpenAI-compatible provider."""
        if self.settings.environment == "test":
            return None
        history = self._load_conversation_history(conversation_id)
        topic = self._last_discussed_title.get(conversation_id)
        sys_prompt = self.ORBIT_SYSTEM_PROMPT
        if topic and topic.get("title"):
            sys_prompt += f" [Active conversation topic: '{topic['title']}' ({topic.get('release_year') or 'N/A'}, {topic.get('media_type', 'title')}). Resolve 'it', 'that', 'the last one', etc. to this title unless the user names a new one.]"
        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}] + history + [{"role": "user", "content": text}]

        use_ollama = self.settings.ai_provider.lower() == "ollama"
        ollama_model = self._resolve_ollama_model(self.settings.ollama_base_url) if use_ollama else None

        if not ollama_model and not self.settings.active_ai_api_key:
            return None

        req_conf = False
        conf_tok = None
        last_action = None
        last_data: dict[str, Any] = {}

        try:
            for _ in range(3):
                if ollama_model:
                    resp = httpx.post(
                        f"{self.settings.ollama_base_url.rstrip('/')}/api/chat",
                        json={"model": ollama_model, "messages": messages, "tools": self.TOOL_DEFINITIONS, "stream": False},
                        timeout=30.0,
                    )
                    if resp.status_code != 200:
                        return None
                    msg = resp.json().get("message", {})
                else:
                    resp = httpx.post(
                        f"{self.settings.resolved_ai_base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.active_ai_api_key}"},
                        json={"model": self.settings.ai_model, "messages": messages, "tools": self.TOOL_DEFINITIONS, "temperature": 0.2},
                        timeout=20.0,
                    )
                    if resp.status_code != 200:
                        logger.warning("[ORBIT:LLM] Provider returned status=%s; falling back to grounded handler.", resp.status_code)
                        return None
                    msg = resp.json()["choices"][0]["message"]

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    content = (msg.get("content") or "").strip()
                    if content:
                        return {
                            "reply": content,
                            "action_taken": last_action or "orbit_conversation",
                            "data": last_data,
                            "requires_confirmation": req_conf,
                            "confirmation_token": conf_tok,
                        }
                    return None

                messages.append(msg)
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    tname = fn.get("name", "")
                    raw_args = fn.get("arguments", {})
                    args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    tool_res, t_conf, t_tok = self._execute_tool(tname, args, conversation_id, user_id)
                    last_action = tname
                    last_data = tool_res
                    if t_conf:
                        req_conf = True
                        conf_tok = t_tok
                    self.permissions.log_action(
                        action_name=tname,
                        parameters=args,
                        sources=["orbit_llm_tool"],
                        result_summary=json.dumps(tool_res)[:200],
                        conversation_id=conversation_id,
                        user_id=user_id,
                    )
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id", f"call_{tname}"),
                        "name": tname,
                        "content": json.dumps(tool_res),
                    })
        except httpx.TimeoutException:
            logger.warning("[ORBIT:LLM] Request timed out; falling back to grounded handler.")
            return None
        except Exception as exc:
            logger.warning("[ORBIT:LLM] Error during LLM turn: %s", exc)
            return None
        return None

    def _clear_conversation_transient_state(self, conversation_id: int | None) -> None:
        self._pending_media_actions.pop(conversation_id, None)
        self._pending_media_actions.pop(None, None)
        self._pending_delete_tokens.pop(conversation_id, None)
        self._pending_delete_tokens.pop(None, None)
        self._last_discussed_title.pop(conversation_id, None)
        self._last_discussed_title.pop(None, None)

    def _handle_delete_route(
        self,
        route: Any,
        conversation_id: int | None,
        user_id: int | None,
    ) -> tuple[str, str, bool, str | None, dict[str, Any]]:
        """Deterministic Priority-2 DELETE/REMOVE handler scoped strictly to the user's library."""
        target_q = (route.entity_query or "").strip()
        mtype = route.media_type
        meta = route.metadata or {}

        if meta.get("contextual_this"):
            topic = self._last_discussed_title.get(conversation_id) or self._last_discussed_title.get(None)
            if topic and topic.get("title"):
                target_q = topic["title"]
                mtype = mtype or topic.get("media_type")
            else:
                return (
                    "delete_clarify_target",
                    "Which movie or series do you want to delete from your library?",
                    False,
                    None,
                    {"route": route.to_dict()},
                )

        if not target_q:
            return (
                "delete_clarify_target",
                "Which movie or series do you want to delete from your library?",
                False,
                None,
                {"route": route.to_dict()},
            )

        # Check for franchise/bulk deletion ONLY when "all" is specified or target is a standalone franchise name (not a specific movie like "Captain Marvel")
        standalone_franchises = {"marvel", "mcu", "marvel cinematic universe", "dc", "dceu", "harry potter", "star wars", "james bond", "lord of the rings"}
        is_franchise_word = target_q.lower() in standalone_franchises
        if meta.get("bulk_all") or is_franchise_word:
            matches = self.resolver.find_local_matches(target_q, media_type=mtype, user_id=user_id, library_only=True)
            # Also check substring in user's library titles for franchise names like "Marvel"
            with self.db.transaction() as conn:
                uid = user_id or self.db.get_default_user_id(conn)
                sql = (
                    "SELECT t.* FROM titles t "
                    "JOIN library_items li ON li.title_id = t.id "
                    "WHERE li.user_id = ? AND LOWER(t.title) LIKE ?"
                )
                params: list[Any] = [uid, f"%{target_q.lower()}%"]
                if mtype:
                    sql += " AND t.media_type = ?"
                    params.append(mtype)
                sub_rows = self.db.fetchall(conn, sql, tuple(params))
            seen_ids = {m["id"] for m in matches}
            for sr in sub_rows:
                if sr["id"] not in seen_ids:
                    matches.append(dict(sr))
                    seen_ids.add(sr["id"])

            if not matches:
                return (
                    "delete_title_not_resolved",
                    f"I couldn't find any '{target_q}' titles in your library. Nothing was deleted.",
                    False,
                    None,
                    {"route": route.to_dict()},
                )

            if meta.get("bulk_all") or len(matches) == 1:
                if len(matches) == 1 and not meta.get("bulk_all"):
                    one = matches[0]
                    logged = self.permissions.log_action(
                        action_name="delete_title",
                        parameters={"title_id": one["id"], "title": one["title"], "media_type": one["media_type"]},
                        affected_records=[{"title_id": one["id"], "title": one["title"], "media_type": one["media_type"]}],
                        status="pending_confirmation",
                        result_summary=f"Awaiting confirmation to delete '{one['title']}' from your library.",
                        conversation_id=conversation_id,
                        requires_confirmation=True,
                        user_id=user_id,
                    )
                    self._pending_delete_tokens[conversation_id] = logged["confirmation_token"]
                    return (
                        "delete_title",
                        f"I found {one['title']} in your library. Do you want to delete it?",
                        True,
                        logged["confirmation_token"],
                        {"pending_action": logged, "route": route.to_dict()},
                    )

                names = ", ".join(m["title"] for m in matches[:8])
                extra = f" (and {len(matches) - 8} more)" if len(matches) > 8 else ""
                logged = self.permissions.log_action(
                    action_name="delete_titles_bulk",
                    parameters={
                        "title_ids": [m["id"] for m in matches],
                        "titles": [m["title"] for m in matches],
                        "scope": target_q,
                    },
                    affected_records=[{"title_id": m["id"], "title": m["title"]} for m in matches],
                    status="pending_confirmation",
                    result_summary=f"Awaiting confirmation to delete {len(matches)} '{target_q}' titles from your library.",
                    conversation_id=conversation_id,
                    requires_confirmation=True,
                    user_id=user_id,
                )
                self._pending_delete_tokens[conversation_id] = logged["confirmation_token"]
                return (
                    "delete_titles_bulk",
                    f"I found {len(matches)} '{target_q}' titles in your library: {names}{extra}. Do you want to delete them?",
                    True,
                    logged["confirmation_token"],
                    {"pending_action": logged, "route": route.to_dict()},
                )

            # Ambiguous franchise without "all" (e.g. "Remove Marvel")
            names = ", ".join(m["title"] for m in matches[:6])
            return (
                "delete_clarify_franchise",
                f"I found multiple {target_q} entries in your library: {names}. Which one do you want to delete, or say 'remove all {target_q} movies'?",
                False,
                None,
                {"candidates": matches[:6], "route": route.to_dict()},
            )

        # Standard single-title deletion scoped to user's library
        res = self.resolver.resolve_single_local(target_q, media_type=mtype, user_id=user_id, library_only=True)
        if res["status"] == "resolved":
            one = res["title"]
            tid = one["id"]
            tname = one["title"]
            resolved_mtype = one["media_type"]
            logged = self.permissions.log_action(
                action_name="delete_title",
                parameters={"title_id": tid, "title": tname, "media_type": resolved_mtype},
                affected_records=[{"title_id": tid, "title": tname, "media_type": resolved_mtype}],
                status="pending_confirmation",
                result_summary=f"Awaiting confirmation to delete '{tname}' from your library.",
                conversation_id=conversation_id,
                requires_confirmation=True,
                user_id=user_id,
            )
            self._pending_delete_tokens[conversation_id] = logged["confirmation_token"]
            return (
                "delete_title",
                f"I found {tname} in your library. Do you want to delete it?",
                True,
                logged["confirmation_token"],
                {"pending_action": logged, "route": route.to_dict()},
            )

        candidates = res.get("candidates", [])
        if res["status"] == "ambiguous" and candidates:
            names = ", ".join(
                f"{c['title']} ({c['media_type']}, {c.get('release_year') or 'year unknown'})"
                for c in candidates[:5]
            )
            return (
                "delete_title_not_resolved",
                f"I found multiple matches for '{target_q}' in your library: {names}. Which one do you want to delete?",
                False,
                None,
                {"candidates": candidates[:5], "route": route.to_dict()},
            )

        return (
            "delete_title_not_resolved",
            f"I couldn't find '{target_q}' in your library. Nothing was deleted.",
            False,
            None,
            {"route": route.to_dict()},
        )

    def _handle_mark_status_route(
        self,
        route: Any,
        conversation_id: int | None,
        user_id: int | None,
    ) -> tuple[str, str, dict[str, Any]]:
        """Deterministic Priority-5 MARK_WATCHED / MARK_UNWATCHED handler with strict DB verification."""
        target_q = (route.entity_query or "").strip()
        target_status = (route.metadata or {}).get("target_status", "watched")
        if target_status == "unwatched":
            target_status = "plan_to_watch"

        if not target_q:
            return (
                "mark_status_clarify",
                "Which movie or series do you want to update?",
                {"success": False, "db_verified": False},
            )

        res = self.resolver.resolve_single_local(
            target_q, media_type=route.media_type, user_id=user_id, library_only=True
        )
        if res["status"] == "not_found":
            return (
                "mark_status_not_found",
                f"I couldn't find '{target_q}' in your library. Nothing was changed.",
                {"action_type": route.intent, "success": False, "db_verified": False},
            )
        if res["status"] == "ambiguous":
            cands = res.get("candidates", [])[:5]
            names = ", ".join(f"{c['title']} ({c['media_type']})" for c in cands)
            return (
                "mark_status_ambiguous",
                f"I found multiple matches for '{target_q}': {names}. Which one do you mean?",
                {"action_type": route.intent, "success": False, "db_verified": False, "candidates": cands},
            )

        one = res["title"]
        tid = int(one["id"])
        tname = one["title"]
        try:
            updated = self.library.update_title(tid, {"status": target_status}, user_id=user_id)
            with self.db.transaction() as conn:
                uid = user_id or self.db.get_default_user_id(conn)
                row = self.db.fetchone(
                    conn,
                    "SELECT status FROM library_items WHERE user_id = ? AND title_id = ?",
                    (uid, tid),
                )
            verified = bool(row and row["status"] == target_status)
            if not verified:
                return (
                    "mark_status_failed",
                    f"Could not verify the status update for '{tname}' in the database.",
                    {
                        "action_type": route.intent,
                        "target_record": {"title_id": tid, "title": tname},
                        "success": False,
                        "db_verified": False,
                        "error_details": "Database verification mismatch.",
                    },
                )
            self.permissions.log_action(
                action_name="mark_watch_status",
                parameters={"title_id": tid, "title": tname, "status": target_status},
                affected_records=[{"title_id": tid, "title": tname, "status": target_status}],
                sources=["local_database"],
                result_summary=f"Verified status='{target_status}' for '{tname}'.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            return (
                "mark_watch_status",
                f"Marked '{tname}' as {target_status.replace('_', ' ')} in your library.",
                {
                    "action_type": route.intent,
                    "target_record": {"title_id": tid, "title": tname, "media_type": one["media_type"]},
                    "success": True,
                    "db_verified": True,
                    "updated_record": {"status": row["status"], "title": updated.get("title")},
                },
            )
        except Exception as exc:
            return (
                "mark_status_failed",
                f"Failed to update '{tname}': {exc}",
                {
                    "action_type": route.intent,
                    "target_record": {"title_id": tid, "title": tname},
                    "success": False,
                    "db_verified": False,
                    "error_details": str(exc),
                },
            )

    def handle_message(self, message: str, conversation_id: int | None = None, voice_input: bool = False, user_id: int | None = None) -> dict[str, Any]:
        """Parse intent via deterministic priority router, execute real Cinephile OS tools, enforce confirmation gates, and log actions."""
        text = message.strip()
        low = text.lower()
        action_taken = None
        data: dict[str, Any] = {}
        reply = ""
        requires_confirmation = False
        confirmation_token = None
        media_action_to_store: dict[str, Any] | None = None
        awaiting_media_choice = False
        cancelled_media_action = False

        has_pending_any = bool(
            self._pending_media_actions.get(conversation_id)
            or self._pending_media_actions.get(None)
            or self._pending_delete_tokens.get(conversation_id)
            or self._pending_delete_tokens.get(None)
            or (self.orbit_conv is not None and self.orbit_conv.has_pending(conversation_id))
        )
        route = CommandRouterService.route(text, has_pending=has_pending_any)

        # Priority 1: EXIT / STOP_LISTENING / CANCEL / FORGET / NEW_CONVERSATION (always before title matching or LLM!)
        if route.intent == "EXIT":
            self._clear_conversation_transient_state(conversation_id)
            if self.orbit_conv is not None:
                oc_res = self.orbit_conv.cmd_svc.execute_command("exit", conversation_id=conversation_id, user_id=user_id)
                return {
                    "conversation_id": None,
                    "reply": oc_res["reply"],
                    "voice_speech_text": oc_res["reply"],
                    "action_taken": "voice_exit",
                    "requires_confirmation": False,
                    "confirmation_token": None,
                    "data": {**oc_res["data"], "route": route.to_dict()},
                }
            return {
                "conversation_id": None,
                "reply": "Voice assistant stopped. Goodbye, Boss.",
                "voice_speech_text": "Voice assistant stopped. Goodbye, Boss.",
                "action_taken": "voice_exit",
                "requires_confirmation": False,
                "confirmation_token": None,
                "data": {"state": "INACTIVE", "exit_assistant": True, "route": route.to_dict()},
            }

        if route.intent == "STOP_LISTENING":
            return {
                "conversation_id": conversation_id,
                "reply": "Microphone paused, Boss.",
                "voice_speech_text": "Microphone paused, Boss.",
                "action_taken": "stop_listening",
                "requires_confirmation": False,
                "confirmation_token": None,
                "data": {"stop_listening": True, "route": route.to_dict()},
            }

        if route.intent == "CANCEL":
            pending_tok = self._pending_delete_tokens.pop(conversation_id, None) or self._pending_delete_tokens.pop(None, None)
            if pending_tok:
                try:
                    self.confirm_action(pending_tok, False)
                except Exception:
                    pass
            pm = self._pending_media_actions.get(conversation_id) or self._pending_media_actions.get(None)
            if pm:
                self._clear_pending_media(pm)
            if self.orbit_conv is not None:
                self.orbit_conv.state_svc.clear_pending(conversation_id)
            reply = "Task aborted, Boss." if "abort" in low else "Cancelled, Boss. Your library was not changed."
            conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
            return {
                "conversation_id": conv_id,
                "reply": reply,
                "voice_speech_text": reply,
                "action_taken": "conversation_abort",
                "requires_confirmation": False,
                "confirmation_token": None,
                "data": {"route": route.to_dict()},
            }

        if route.intent in ("FORGET_CONVERSATION", "NEW_CONVERSATION"):
            self._clear_conversation_transient_state(conversation_id)
            if self.orbit_conv is not None:
                cmd_key = "forget_conversation" if route.intent == "FORGET_CONVERSATION" else "start_fresh"
                oc_res = self.orbit_conv.cmd_svc.execute_command(cmd_key, conversation_id=conversation_id, user_id=user_id)
                new_conv_id = oc_res.get("conversation_id")
                snap = self.orbit_conv.state_svc.status_snapshot(new_conv_id)
                return {
                    "conversation_id": new_conv_id,
                    "reply": oc_res["reply"],
                    "voice_speech_text": oc_res["reply"],
                    "action_taken": oc_res["action_taken"],
                    "requires_confirmation": False,
                    "confirmation_token": None,
                    "data": {**oc_res["data"], "route": route.to_dict()},
                    **snap,
                }

        # Pending voice/chat Yes/No confirmation for DELETE
        pending_del_tok = self._pending_delete_tokens.get(conversation_id) or (
            self._pending_delete_tokens.get(None) if conversation_id is not None else None
        )
        if pending_del_tok:
            yn = IntentDetectionService.classify_yes_no(text)
            if yn == "yes":
                self._pending_delete_tokens.pop(conversation_id, None)
                self._pending_delete_tokens.pop(None, None)
                conf = self.confirm_action(pending_del_tok, True)
                res_obj = conf.get("result") or {}
                if res_obj.get("deleted") and res_obj.get("verified"):
                    reply = f"Deleted {res_obj.get('title', 'the entry')} from your library."
                    action_taken = "delete_title_confirmed"
                elif res_obj.get("deleted_count") is not None:
                    reply = f"Deleted {res_obj['deleted_count']} entries from your library."
                    action_taken = "delete_titles_bulk_confirmed"
                else:
                    reply = "Deletion could not be verified, Boss."
                    action_taken = "delete_title_failed"
                conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
                return {
                    "conversation_id": conv_id,
                    "reply": reply,
                    "voice_speech_text": reply,
                    "action_taken": action_taken,
                    "requires_confirmation": False,
                    "confirmation_token": None,
                    "data": conf,
                }
            if yn == "no":
                self._pending_delete_tokens.pop(conversation_id, None)
                self._pending_delete_tokens.pop(None, None)
                conf = self.confirm_action(pending_del_tok, False)
                reply = "Deletion cancelled, Boss. Nothing was removed from your library."
                conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
                return {
                    "conversation_id": conv_id,
                    "reply": reply,
                    "voice_speech_text": reply,
                    "action_taken": "delete_title_cancelled",
                    "requires_confirmation": False,
                    "confirmation_token": None,
                    "data": conf,
                }

        # Resolve pending media-type disambiguation BEFORE routing (unless Priority 1 EXIT/CANCEL)
        pending_media = self._pending_media_actions.get(conversation_id)
        if pending_media is None and conversation_id is not None:
            pending_media = self._pending_media_actions.get(None)
        if pending_media and route.intent not in ("EXIT", "STOP_LISTENING", "CANCEL", "FORGET_CONVERSATION", "NEW_CONVERSATION"):
            chosen_type = self._media_type_from_text(text)
            if chosen_type:
                self._clear_pending_media(pending_media)
                label = {"movie": "movie", "series": "series", "anime": "anime"}[chosen_type]
                text = f"{pending_media['action']} {label} {pending_media['title']}"
                if pending_media["action"] == "add" and pending_media.get("in_watchlist"):
                    text += " to my watchlist"
                low = text.lower()
                pending_media = None
                route = CommandRouterService.route(text, has_pending=False)
            else:
                awaiting_media_choice = True

        # Priority 2: DELETE / REMOVE (MUST execute before orbit_conv franchise-add or LLM!)
        if route.intent == "DELETE":
            action_taken, reply, requires_confirmation, confirmation_token, data = self._handle_delete_route(
                route, conversation_id=conversation_id, user_id=user_id
            )
            conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
            if confirmation_token:
                self._pending_delete_tokens[conv_id] = confirmation_token
            elif action_taken == "delete_title_not_resolved" and data.get("candidates"):
                m_store = {"action": "delete", "title": route.entity_query or "", "in_watchlist": False}
                self._pending_media_actions[conv_id] = m_store
                self._pending_media_actions[conversation_id] = m_store
            return {
                "conversation_id": conv_id,
                "reply": reply,
                "voice_speech_text": reply,
                "action_taken": action_taken,
                "requires_confirmation": requires_confirmation,
                "confirmation_token": confirmation_token,
                "data": data,
            }

        # Priority 5: MARK WATCHED / UNWATCHED (deterministic with DB verification)
        if route.intent in ("MARK_WATCHED", "MARK_UNWATCHED") and not (
            self.orbit_conv is not None and self.orbit_conv.has_pending(conversation_id)
        ):
            action_taken, reply, data = self._handle_mark_status_route(
                route, conversation_id=conversation_id, user_id=user_id
            )
            conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
            return {
                "conversation_id": conv_id,
                "reply": reply,
                "voice_speech_text": reply,
                "action_taken": action_taken,
                "requires_confirmation": False,
                "confirmation_token": None,
                "data": data,
            }

        # 0a. ORBIT multi-turn conversation & TMDB-first identification / watchlist / season selection
        if self.orbit_conv is not None and not pending_media:
            stripped_polite = re.sub(r"^(?:yo\s+orbit|hey\s+orbit|orbit|please|can\s+you|could\s+you)[,:\s]+", "", low, flags=re.I).strip()
            ctrl_cmd = self.orbit_conv.intent_svc.classify_control_command(text)
            can_search_online = bool(self.settings.tmdb_api_key) or (
                self.settings.environment != "test" and self.orbit_conv.provider_svc is not None
            )
            should_route_orbit = (
                ctrl_cmd is not None
                or self.orbit_conv.has_pending(conversation_id)
                or (route.intent != "DELETE" and FranchiseRecognitionService.detect_franchise(text) is not None)
                or bool(re.search(r"\b(?:to\s+pending|as\s+watched|to\s+watched|to\s+rewatch|which\s+one)\b", low))
                or (can_search_online and route.intent == "ADD")
            )
            if should_route_orbit:
                oc_res = self.orbit_conv.handle_add_or_followup(text, conversation_id=conversation_id, user_id=user_id)
                if oc_res is not None:
                    target_conv_id = oc_res.get("conversation_id") if oc_res.get("action_taken") in ("forget_conversation", "start_fresh") else conversation_id
                    conv_id = self._save_conversation_turn(target_conv_id, text, oc_res["reply"], user_id=user_id)
                    if target_conv_id is None:
                        self.orbit_conv.migrate_pending_state(None, conv_id)
                    snap = self.orbit_conv.state_svc.status_snapshot(conv_id)
                    return {
                        "conversation_id": conv_id,
                        "reply": oc_res["reply"],
                        "voice_speech_text": oc_res["reply"],
                        "action_taken": oc_res["action_taken"],
                        "requires_confirmation": False,
                        "confirmation_token": None,
                        "data": oc_res["data"],
                        **snap,
                    }

        # 0. Try natural LLM turn ONLY for SEARCH / CONVERSATION (never for EXIT/DELETE/ADD/REWATCH/MARK_WATCHED)
        if not pending_media and route.intent in ("SEARCH", "CONVERSATION"):
            llm_res = self._try_llm_turn(text, conversation_id, user_id)
            if llm_res is not None:
                conv_id = self._save_conversation_turn(conversation_id, text, llm_res["reply"], user_id=user_id)
                return {
                    "conversation_id": conv_id,
                    "reply": llm_res["reply"],
                    "voice_speech_text": llm_res["reply"],
                    "action_taken": llm_res["action_taken"],
                    "requires_confirmation": llm_res["requires_confirmation"],
                    "confirmation_token": llm_res["confirmation_token"],
                    "data": llm_res["data"],
                }

        # 0b. Natural conversational greetings for ORBIT when running in deterministic mode
        if re.match(r"^(?:yo\s+orbit|hey\s+orbit|hi\s+orbit|hello\s+orbit|orbit|yo\s+jarvis|hey\s+jarvis)[!,.?\s]*$", low):
            reply = "Yo Boss! Systems online. What are we doing today?"
            conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
            return {
                "conversation_id": conv_id,
                "reply": reply,
                "voice_speech_text": reply,
                "action_taken": "orbit_greeting",
                "requires_confirmation": False,
                "confirmation_token": None,
                "data": {},
            }

        # 1. Destructive action check: delete a title (MUST require confirmation)
        delete_request = None
        delete_action = re.match(r"^(?:delete|remove)\s+", text, flags=re.I)
        if delete_action:
            target_q, media_type, _ = self._clean_media_target(text, delete_action.group(0).strip())
            delete_request = {"title": target_q, "media_type": media_type}

        if awaiting_media_choice:
            reply = "Please choose movie, TV/web series, or anime. I haven't changed your library."
            action_taken = "await_media_type"
            data = {"pending_action": pending_media}
        elif cancelled_media_action:
            reply = "Okay, I cancelled that request. Your library was not changed."
            action_taken = "cancel_media_action"
        elif delete_request and delete_request["title"]:
            target_q = delete_request["title"]
            if not delete_request["media_type"]:
                reply, data = self._media_type_prompt("delete", target_q)
                media_action_to_store = {"action": "delete", "title": target_q, "in_watchlist": False}
                action_taken = "clarify_delete_media_type"
            else:
                res = self.resolver.resolve_single_local(target_q, media_type=delete_request["media_type"])
                if res["status"] == "resolved":
                    tid = res["title"]["id"]
                    tname = res["title"]["title"]
                    logged = self.permissions.log_action(
                        action_name="delete_title",
                        parameters={"title_id": tid, "title": tname, "media_type": delete_request["media_type"]},
                        affected_records=[{"title_id": tid, "title": tname, "media_type": delete_request["media_type"]}],
                        status="pending_confirmation",
                        result_summary=f"Awaiting confirmation to permanently delete '{tname}'.",
                        conversation_id=conversation_id,
                        requires_confirmation=True,
                        user_id=user_id,
                    )
                    requires_confirmation = True
                    confirmation_token = logged["confirmation_token"]
                    action_taken = "delete_title"
                    reply = f"Permanently delete '{tname}' ({delete_request['media_type']})? This can't be undone. Confirm or cancel."
                    data = {"pending_action": logged}
                else:
                    candidates = res.get("candidates", [])
                    if res["status"] == "ambiguous" and candidates:
                        names = ", ".join(f"{c['title']} ({c.get('release_year') or 'year unknown'})" for c in candidates[:5])
                        reply = f"I found more than one {delete_request['media_type']} match for '{target_q}': {names}. Tell me the year or exact title."
                    else:
                        reply = f"I couldn't find a {delete_request['media_type']} called '{target_q}' in your library. Nothing was deleted."
                    action_taken = "delete_title_not_resolved"

        # 2. Generate PDF report
        elif "pdf" in low or ("report" in low and any(k in low for k in ("make", "generate", "create", "export"))):
            rtype = "complete_history"
            if "favorite" in low and "series" in low:
                rtype = "favorite_series"
            elif "favorite" in low:
                rtype = "favorite_movies"
            elif "series" in low or "show" in low:
                rtype = "watched_series"
            elif "movie" in low:
                rtype = "watched_movies"
            yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", low)
            yr = int(yr_m.group(1)) if yr_m else None
            pdf_res = self.pdf_gen.generate_report(report_type=rtype, year=yr, user_id=user_id)
            action_taken = "generate_pdf_report"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"report_type": rtype, "year": yr},
                affected_records=[{"export_id": pdf_res["export_id"], "filename": pdf_res["filename"]}],
                sources=["local_database"],
                result_summary=f"Generated PDF {pdf_res['filename']} with {pdf_res['item_count']} titles.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = pdf_res
            reply = f"Generated your {rtype.replace('_', ' ')} PDF ({pdf_res['filename']}, {pdf_res['item_count']} titles). Ready to download at {pdf_res['download_url']}."

        # 3. Add / Import a movie or series
        elif re.match(r"^(?:add|import)\s+", low):
            q_title, mtype, in_wl = self._clean_media_target(text, "add")
            if not q_title:
                reply = "Tell me the title you want to add."
                action_taken = "import_title_missing_name"
            elif not mtype:
                reply, data = self._media_type_prompt("add", q_title)
                data["in_watchlist"] = in_wl
                media_action_to_store = {"action": "add", "title": q_title, "in_watchlist": in_wl}
                action_taken = "clarify_add_media_type"
            else:
                imp = self.importer.one_command_import(q_title, media_type=mtype, in_watchlist=in_wl, user_id=user_id)
                if imp["status"] == "provider_unconfigured":
                    # Keep manual local creation available while respecting the explicitly chosen media type.
                    created = self.library.create_title(
                        {
                            "media_type": mtype,
                            "title": q_title,
                            "status": "watchlist" if in_wl else "plan_to_watch",
                            "in_watchlist": in_wl,
                            "source_confidence": 0.5,
                        },
                        user_id=user_id,
                    )
                    data = {"import_status": "added_local_stub", "provider_notice": imp["message"], "title": created["title"]}
                    reply = (
                        f"Added '{created['title']['title']}' as a {mtype} to your {'watchlist' if in_wl else 'library'}. "
                        f"Note: TMDB_API_KEY is not configured, so external metadata was not fetched."
                    )
                else:
                    data = imp
                    err_part = f" ({imp['error']})" if imp.get("error") else ""
                    reply = f"Import status for '{q_title}' ({mtype}): {imp['status']}{err_part}."
                action_taken = "import_title"
                self.permissions.log_action(
                    action_name=action_taken,
                    parameters={"query": q_title, "media_type": mtype, "in_watchlist": in_wl},
                    affected_records=[{"title": q_title, "media_type": mtype}],
                    sources=["tmdb" if self.settings.tmdb_api_key else "local_library"],
                    result_summary=reply,
                    conversation_id=conversation_id,
                    user_id=user_id,
                )

        # 4. Viewing statistics / hours watched
        elif any(k in low for k in ("how many hours", "statistics", "stats", "viewing hours", "watch time")):
            yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", low)
            yr = int(yr_m.group(1)) if yr_m else (datetime.now(timezone.utc).year if "this year" in low else None)
            stats = self.analytics.get_overview(year=yr, user_id=user_id)
            k = stats["kpis"]
            action_taken = "get_statistics"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"year": yr},
                sources=["local_database"],
                result_summary=f"Reported {k['total_actual_viewing_hours']}h across {k['total_viewing_sessions']} sessions.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = stats
            scope_lbl = f"in {yr}" if yr else "overall"
            reply = (
                f"Your viewing statistics ({scope_lbl}): {k['total_actual_viewing_hours']} actual viewing hours across "
                f"{k['total_viewing_sessions']} sessions, {k['total_movies_watched']} movies watched, "
                f"{k['total_series_watched']} series watched, and {k['total_episodes_watched']} episodes watched."
            )

        # 5. Most rewatched
        elif "most rewatched" in low or "rewatched movies" in low:
            rw = self.rewatch.most_rewatched(user_id=user_id)
            action_taken = "get_most_rewatched"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={},
                sources=["local_database"],
                result_summary=f"Returned {len(rw)} most rewatched titles.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = {"most_rewatched": rw}
            if rw:
                top_str = ", ".join(f"{r['title']} ({r['rewatch_count']}x)" for r in rw[:5])
                reply = f"Your most rewatched titles: {top_str}."
            else:
                reply = "You don't have any recorded rewatches yet."

        # 6. Recommendations
        elif "recommend" in low:
            genre_hint = None
            for g in ("thriller", "sci-fi", "science fiction", "drama", "action", "horror", "comedy", "crime", "mystery", "animation"):
                if g in low:
                    genre_hint = g
                    break
            recs = self.recommender.generate_recommendations(genre_filter=genre_hint, limit=5, user_id=user_id)
            action_taken = "get_recommendations"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"genre_filter": genre_hint},
                sources=["cinema_dna", "local_library"],
                result_summary=f"Generated {len(recs['recommendations'])} recommendations.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = recs
            if recs["recommendations"]:
                names = ", ".join(f"{r['title']} ({r['match_score']}% match)" for r in recs["recommendations"])
                reply = f"Recommended titles based on your Cinema DNA: {names}."
            else:
                reply = "No matching unwatched titles found in your library for that filter yet. Import more titles to expand recommendations."

        # 7. Why do I like <Director> / Cinema DNA
        elif "why do i like" in low or "cinema dna" in low or "my taste" in low:
            dir_m = re.search(r"why do i like\s+(.+?)(?:\s+films|\s+movies|\?|$)", text, re.I)
            if dir_m:
                dname = dir_m.group(1).strip(" .!?")
                exp = self.taste.explain_director_affinity(dname, user_id=user_id)
                data = exp
                reply = exp["explanation"]
            else:
                dna = self.taste.compute_cinema_dna(user_id=user_id)
                data = dna
                reply = " ".join(dna["why_this_profile"])
            action_taken = "explain_taste"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"query": text},
                sources=["cinema_dna"],
                result_summary=reply[:180],
                conversation_id=conversation_id,
                user_id=user_id,
            )

        # 7b. Deterministic runtime lookup ("How long is Interstellar?")
        elif route.intent == "SEARCH" and route.entity_query and re.search(r"\b(?:how\s+long|runtime)\b", low):
            info = self._lookup_title_info(route.entity_query, user_id=user_id)
            action_taken = "lookup_title_info"
            data = info
            if info.get("found"):
                rt_min = info.get("official_runtime_minutes")
                tname = info.get("title", route.entity_query)
                if rt_min:
                    reply = f"{tname} has a runtime of {rt_min} minutes."
                else:
                    reply = f"I found {tname}, but its official runtime is currently unknown."
            else:
                reply = f"I couldn't find verified runtime information for '{route.entity_query}'."

        # 8. Explicit check / update policy
        elif any(k in low for k in ("check for new seasons", "update ", "streaming in", "upcoming movies")):
            res = self.backup.explicit_refresh(check_type="explicit_agent_check")
            action_taken = "explicit_check"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"query": text},
                sources=["explicit_refresh"],
                result_summary=res.get("message", "Explicit check executed."),
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = res
            reply = res.get("message", "Explicit check completed.")

        # 9. Natural-language viewing log ("I watched ...", "I rewatched ...")
        elif re.match(r"^(?:i\s+)?(?:watched|rewatched|finished)\s+", low):
            log_res = self.history.parse_and_execute_natural_command(text, user_id=user_id)
            action_taken = "record_viewing"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"command": text},
                sources=["local_database"],
                result_summary=f"Viewing log status: {log_res.get('status')}",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = log_res
            if log_res.get("status") == "recorded":
                reply = "Recorded your viewing session and updated your watch history."
            elif log_res.get("status") == "needs_rewatch_confirmation":
                reply = log_res["message"]
            else:
                reply = f"Could not log viewing directly ({log_res.get('status')}). Make sure the title is in your library."

        # 10. Search / Find library items (ONLY when explicitly asked to find/show/search/list; never dump DB on unknown input)
        elif re.search(r"\b(?:find|show|search|list)\b", low):
            yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", low)
            yr = int(yr_m.group(1)) if yr_m else None
            status_f = "watched" if "watched" in low else None
            mtype_f = "movie" if "movie" in low else ("series" if ("series" in low or "show" in low) else None)
            lib = self.library.list_library(media_type=mtype_f, status=status_f, year=yr, page_size=25, user_id=user_id)
            dir_m = re.search(r"(?:find|show)\s+(?:all\s+)?(.+?)\s+(?:movies|films|series|shows)", text, re.I)
            items = lib["items"]
            if dir_m and dir_m.group(1).lower() not in ("my", "watched", "my watched", "all"):
                needle = dir_m.group(1).strip().lower()
                items = [
                    it for it in items
                    if any(needle in d.lower() for d in it.get("directors", [])) or needle in it["title"].lower()
                ]
            action_taken = "search_library"
            self.permissions.log_action(
                action_name=action_taken,
                parameters={"query": text, "year": yr, "status": status_f},
                sources=["local_database"],
                result_summary=f"Found {len(items)} matching library items.",
                conversation_id=conversation_id,
                user_id=user_id,
            )
            data = {"count": len(items), "items": items}
            if items:
                reply = f"Found {len(items)} matching title(s): " + ", ".join(it["title"] for it in items[:8]) + "."
            else:
                reply = "No matching titles found in your library for that query."
        elif re.match(r"^(?:rate|give)\s+(.+?)\s+(\d+(?:\.\d+)?)(?:\s*/\s*10|\s+out\s+of\s+10)?$", low):
            rm = re.match(r"^(?:rate|give)\s+(.+?)\s+(\d+(?:\.\d+)?)(?:\s*/\s*10|\s+out\s+of\s+10)?$", text, re.I)
            if rm:
                res = self._rate_or_note_title(rm.group(1).strip(), rating=float(rm.group(2)), user_id=user_id)
                action_taken = "rate_title"
                data = res
                reply = res["message"]
        elif re.match(r"^(?:add\s+note\s+(?:to|for)|note\s+(?:on|for))\s+([^:]+):\s*(.+)$", low):
            nm = re.match(r"^(?:add\s+note\s+(?:to|for)|note\s+(?:on|for))\s+([^:]+):\s*(.+)$", text, re.I)
            if nm:
                res = self._rate_or_note_title(nm.group(1).strip(), note=nm.group(2).strip(), user_id=user_id)
                action_taken = "note_title"
                data = res
                reply = res["message"]
        if re.search(r"\b(?:check\s+on\s+the\s+internet|search\s+online|verify\s+(?:this\s+)?online|find\s+the\s+latest\s+information)\b", low):
            stripped_q = re.sub(
                r"^.*?(?:check\s+on\s+the\s+internet|search\s+online|verify\s+(?:this\s+)?online|find\s+the\s+latest\s+information)[.,:\s]*",
                "",
                text,
                flags=re.I,
            ).strip()
            sm = re.search(r"(?:seasons?\s+(?:are\s+there\s+)?(?:in|of)\s+)(.+?)$|(?:about\s+)(.+?)$", stripped_q or text, re.I)
            ctx_topic = self._last_discussed_title.get(conversation_id)
            target_q = (next((g.strip(" ?.!") for g in (sm.groups() if sm else ()) if g), "") if sm else "") or (ctx_topic["title"] if ctx_topic else stripped_q)
            if target_q and self.orbit_conv is not None and self.orbit_conv.provider_svc is not None:
                prov = self.orbit_conv.provider_svc
                tmdb_cnt = None
                tvm_cnt = None
                tname = target_q
                if self.settings.tmdb_api_key:
                    ts = self.orbit_conv.researcher.search_tmdb(target_q, media_type="series")
                    if ts.get("results"):
                        td = self.orbit_conv.researcher.fetch_tmdb_details(ts["results"][0]["external_id"], "series").get("data")
                        if td:
                            tname = td.get("title") or tname
                            tmdb_cnt = len([s for s in (td.get("seasons") or []) if int(s.get("season_number", 0)) > 0])
                tvm = prov.search_tvmaze(target_q)
                if tvm.get("results"):
                    tvd = prov.fetch_tvmaze_seasons(str(tvm["results"][0]["external_id"])).get("data")
                    if tvd:
                        tname = tvd.get("title") or tname
                        tvm_cnt = len([s for s in (tvd.get("seasons") or []) if int(s.get("season_number", 0)) > 0])
                action_taken = "online_fact_verification"
                data = {"title": tname, "tmdb_seasons": tmdb_cnt, "tvmaze_seasons": tvm_cnt}
                if tmdb_cnt is not None and tvm_cnt is not None:
                    if tmdb_cnt == tvm_cnt:
                        reply = f"I checked TMDB and TVmaze online: {tname} has {tvm_cnt} seasons (parts)."
                    else:
                        reply = f"I checked online sources for {tname}: TVmaze lists {tvm_cnt} seasons while TMDB lists {tmdb_cnt} seasons (often due to split parts on streaming platforms)."
                elif tvm_cnt is not None or tmdb_cnt is not None:
                    cnt = tvm_cnt if tvm_cnt is not None else tmdb_cnt
                    src = "TVmaze" if tvm_cnt is not None else "TMDB"
                    reply = f"I checked {src} online: {tname} has {cnt} seasons."
                else:
                    reply = f"I searched online for '{target_q}', Boss, but couldn't verify its season count right now."
                self._last_discussed_title[conversation_id] = {"title": tname, "media_type": "series"}
        elif re.search(r"\b(?:how\s+many\s+seasons|seasons?\s+(?:in|of)|when\s+was\s+(?:the\s+)?last\s+(?:one|season)\s+released)\b", low):
            sm = re.search(r"(?:seasons?\s+(?:are\s+there\s+)?(?:in|of)\s+)(.+?)$", text, re.I)
            ctx_topic = self._last_discussed_title.get(conversation_id)
            series_q = (sm.group(1).strip(" ?.!") if sm else "") or (ctx_topic["title"] if ctx_topic else "")
            if series_q and self.orbit_conv is not None:
                ident = self.orbit_conv.identifier.identify(series_q, preferred_media_type="series")
                cand = ident.get("selected") or (ident.get("candidates") or [None])[0]
                if cand:
                    s_info = self.orbit_conv.season_det.inspect_series_seasons(str(cand["external_id"]), candidate=cand)
                    if s_info.get("available") and s_info.get("data"):
                        released = s_info.get("released_seasons") or []
                        upcoming = s_info.get("upcoming_seasons") or []
                        tname = s_info["data"].get("title") or cand.get("title") or series_q
                        self._last_discussed_title[conversation_id] = {"title": tname, "media_type": "series", "release_year": s_info["data"].get("release_year")}
                        action_taken = "season_lookup"
                        data = {"title": tname, "released_count": len(released), "upcoming_count": len(upcoming), "released_seasons": released}
                        if "last" in low and "released" in low and released:
                            last_s = released[-1]
                            reply = f"The last released season of {tname} (Season {last_s.get('season_number')}) aired on {last_s.get('air_date') or 'an unlisted date'}."
                        else:
                            up_note = f" (plus {len(upcoming)} upcoming)" if upcoming else ""
                            reply = f"{tname} has {len(released)} released seasons{up_note}."
        elif re.search(r"\b(?:who\s+is|who's|main\s+lead|lead\s+actor|starring|cast\s+of|who\s+directed|director\s+of|tell\s+me\s+about)\b", low):
            q_m = re.search(
                r"(?:main\s+lead|lead\s+actor|hero|star|cast|director)\s+(?:of|in|for)\s+(.+?)$|who\s+directed\s+(.+?)$|tell\s+me\s+about\s+(.+?)$",
                text,
                re.I,
            )
            ctx_topic = self._last_discussed_title.get(conversation_id)
            raw_q = next((g.strip(" ?.!") for g in (q_m.groups() if q_m else ()) if g), "").strip()
            if raw_q.lower() in ("it", "that", "this", "the movie", "the series", "that movie", "that series", "") and ctx_topic:
                title_query = ctx_topic["title"]
            else:
                title_query = raw_q or text
            info = self._lookup_title_info(title_query, user_id=user_id)
            if info.get("found"):
                self._last_discussed_title[conversation_id] = info
            action_taken = "lookup_title_info"
            data = info
            if not info.get("found"):
                reply = f"No data found for '{title_query}' in your library or online metadata, Boss."
            else:
                cast_list = info.get("cast") or []
                dir_list = info.get("directors") or []
                yr_txt = f" ({info['release_year']})" if info.get("release_year") else ""
                loc_txt = f" [In your {info['library_status']}]" if info.get("in_library") else " [From online metadata — not in your library yet]"
                if "director" in low or "directed" in low:
                    reply = (
                        f"{info['title']}{yr_txt} was directed by {', '.join(dir_list)}." + loc_txt
                        if dir_list
                        else f"I found {info['title']}{yr_txt}, but director details aren't listed.{loc_txt}"
                    )
                elif any(w in low for w in ("lead", "actor", "hero", "star", "cast")):
                    reply = (
                        f"The main lead / cast of {info['title']}{yr_txt}: {', '.join(cast_list[:4])}." + loc_txt
                        if cast_list
                        else f"I found {info['title']}{yr_txt}, but cast details aren't listed.{loc_txt}"
                    )
                else:
                    parts = [f"{info['title']}{yr_txt} ({info.get('media_type', 'title')})"]
                    if cast_list:
                        parts.append(f"Cast: {', '.join(cast_list[:3])}")
                    if info.get("overview"):
                        parts.append(info["overview"][:180])
                    reply = " — ".join(parts) + loc_txt
        elif re.search(
            r"\b(?:how\s+are\s+you|how\s+r\s+u|kaise\s+ho|kya\s+haal|what'?s\s+up|are\s+you\s+there|what\s+are\s+you\s+doing|who\s+are\s+you|what\s+can\s+you\s+do|tell\s+me\s+something\s+interesting|good\s+morning|good\s+afternoon|good\s+evening|good\s+night|hello|hi\s+orbit|hey\s+there|thank\s+you|thanks|that'?s\s+wrong|try\s+again|never\s+mind|nevermind|that'?s\s+all|goodbye|bye)\b",
            low,
        ):
            action_taken = "general_chat"
            if re.search(r"\b(?:how\s+are\s+you|how\s+r\s+u|kaise\s+ho|kya\s+haal|what'?s\s+up)\b", low):
                reply = "I'm doing well, Boss! All systems are ready. What are we watching or looking up?"
            elif re.search(r"\b(?:are\s+you\s+there)\b", low):
                reply = "Right here, Boss. Go ahead."
            elif re.search(r"\b(?:what\s+are\s+you\s+doing)\b", low):
                reply = "Standing by and keeping your cinema library ready, Boss."
            elif re.search(r"\b(?:tell\s+me\s+something\s+interesting)\b", low):
                reply = "Fun cinema fact, Boss: Christopher Nolan grew 500 acres of real corn for Interstellar and sold it at a profit after filming wrapped."
            elif re.search(r"\b(?:that'?s\s+wrong|try\s+again)\b", low):
                reply = "Got it, Boss — tell me what you meant and I'll fix it right away."
            elif re.search(r"\b(?:never\s+mind|nevermind)\b", low):
                reply = "No problem, Boss. Moving on."
            elif re.search(r"\b(?:that'?s\s+all|goodbye|bye)\b", low):
                reply = "Anytime, Boss. I'll be listening in the background whenever you need me."
            elif re.search(r"\b(?:who\s+are\s+you|what\s+can\s+you\s+do)\b", low):
                reply = "I'm ORBIT, your personal cinema AI, Boss. I can add movies & series with season tracking, look up cast & directors, recommend unwatched titles from the internet, rate your library, and export PDF/Excel reports."
            elif re.search(r"\b(?:thank\s+you|thanks)\b", low):
                reply = "Anytime, Boss!"
            else:
                reply = "Hey Boss, I'm listening. What would you like to do?"
        elif re.search(r"\b(?:fun\s+movies|comedy\s+movies|what\s+should\s+i\s+watch|watch\s+tonight|pick\s+something)\b", low):
            g_hint = "Comedy" if ("fun" in low or "comedy" in low) else None
            recs = self.recommender.generate_recommendations(genre_filter=g_hint, limit=5, user_id=user_id)
            action_taken = "get_recommendations"
            data = recs
            if recs["recommendations"]:
                names = ", ".join(f"{r['title']} ({r.get('release_year') or 'N/A'})" for r in recs["recommendations"][:4])
                reply = f"Here are fresh unwatched picks for you, Boss: {names}."
            else:
                reply = "I couldn't fetch fresh unwatched picks right now, Boss. Try asking for a specific genre or add a few favorites first."
        else:
            # Before giving up with "I didn't quite catch that", search internet phonetically in case voice misheard a title!
            if self.orbit_conv is not None and self.settings.environment != "test" and len(text.split()) <= 6:
                sp = self.orbit_conv.title_res.resolve_title_spelling(text)
                cands = sp.get("candidates") or []
                if sp.get("status") in ("resolved", "needs_clarification") and cands:
                    opts = ", ".join(f"{i+1}) {c['title']} ({c.get('release_year') or 'N/A'})" for i, c in enumerate(cands[:3]))
                    from app.services.conversation_state_service import ConversationState, PendingQuestionContext
                    q_txt = f"Boss, are you talking about: {opts}? Say the number, name, or 'yes' to add it."
                    self.orbit_conv.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="confirm_title_spelling",
                            title=cands[0]["title"],
                            question=q_txt,
                            expected_answer_type="disambiguation",
                            payload={"suggested_title": cands[0]["title"], "next_intent": "ask_status", "candidates": cands[:3]},
                        ),
                    )
                    action_taken = "confirm_title_spelling"
                    data = {"candidates": cands[:3]}
                    reply = q_txt
            if not reply:
                action_taken = "clarify_intent"
                reply = f"I heard '{text}', Boss. Ask me about any movie or series, say 'add <title>', or ask for fresh recommendations."

        conv_id = self._save_conversation_turn(conversation_id, text, reply, user_id=user_id)
        if media_action_to_store:
            self._pending_media_actions[conv_id] = media_action_to_store
            self._pending_media_actions[conversation_id] = media_action_to_store
        return {
            "conversation_id": conv_id,
            "reply": reply,
            "voice_speech_text": reply,
            "action_taken": action_taken,
            "requires_confirmation": requires_confirmation,
            "confirmation_token": confirmation_token,
            "data": data,
        }

    def confirm_action(self, confirmation_token: str, approved: bool) -> dict[str, Any]:
        pending = self.permissions.get_pending_action(confirmation_token)
        if not pending:
            raise ValueError("Pending confirmation token not found or already resolved.")
        if not approved:
            updated = self.permissions.resolve_pending_action(confirmation_token, "rejected", "Action rejected by user.")
            return {"status": "rejected", "action": updated}

        action_name = pending["action_name"]
        params = pending["parameters"]
        uid = pending.get("user_id")
        if action_name == "delete_title":
            res = self.library.delete_title(int(params["title_id"]), user_id=uid)
            updated = self.permissions.resolve_pending_action(
                confirmation_token, "confirmed", f"Deleted title '{res['title']}' after confirmation."
            )
            return {"status": "confirmed", "result": res, "action": updated}

        if action_name == "delete_titles_bulk":
            deleted_items = []
            for tid in params.get("title_ids") or []:
                deleted_items.append(self.library.delete_title(int(tid), user_id=uid))
            res = {"deleted_count": len(deleted_items), "items": deleted_items, "verified": True}
            updated = self.permissions.resolve_pending_action(
                confirmation_token,
                "confirmed",
                f"Deleted {len(deleted_items)} titles after confirmation.",
            )
            return {"status": "confirmed", "result": res, "action": updated}

        updated = self.permissions.resolve_pending_action(confirmation_token, "confirmed", "Confirmed.")
        return {"status": "confirmed", "action": updated}
