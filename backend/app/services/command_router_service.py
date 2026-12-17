"""CommandRouterService: Deterministic priority-based command routing before any LLM or title matching."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CommandRouteResult:
    priority: int
    intent: str
    raw_transcript: str
    normalized_text: str
    entity_query: str | None = None
    media_type: str | None = None
    matched_title: str | None = None
    matched_record_id: int | None = None
    confidence: float = 1.0
    confirmation_required: bool = False
    execution_status: str = "pending"
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "priority": self.priority,
            "intent": self.intent,
            "raw_transcript": self.raw_transcript,
            "normalized_text": self.normalized_text,
            "entity_query": self.entity_query,
            "media_type": self.media_type,
            "matched_title": self.matched_title,
            "matched_record_id": self.matched_record_id,
            "confidence": self.confidence,
            "confirmation_required": self.confirmation_required,
            "execution_status": self.execution_status,
            "error_message": self.error_message,
            "metadata": self.metadata,
        }


class CommandRouterService:
    """
    Deterministic priority-based command router:
      1. EXIT / STOP / CANCEL
      2. DELETE / REMOVE
      3. EDIT / UPDATE
      4. REWATCH
      5. MARK WATCHED / UNWATCHED
      6. ADD
      7. SEARCH / INFORMATION
      8. GENERAL CONVERSATION
    Explicit commands ALWAYS take priority over movie/series title matching and LLM generation.
    """

    WAKE_PREFIX_RE = re.compile(
        r"^(?:yo\s+orbit|hey\s+orbit|hi\s+orbit|hello\s+orbit|orbit|yo\s+jarvis|hey\s+jarvis|please|can\s+you|could\s+you|would\s+you)[,:\s]+",
        re.I,
    )

    EXIT_PATTERNS = (
        r"^(?:exit|quit|leave)(?:\s+(?:orbit|voice\s+assistant|assistant|now|please))?$",
        r"^(?:stop\s+orbit|stop\s+everything|cancel\s+everything|close\s+(?:voice\s+)?assistant|close\s+orbit|end\s+conversation|end\s+session|turn\s+off\s+orbit|shut\s+down\s+orbit)$",
        r"^(?:stop)$",
        r"^(?:bas|band\s+karo|bas\s+band\s+karo)$",
    )

    STOP_LISTENING_PATTERNS = (
        r"^(?:stop\s+listening|pause\s+listening|mute\s+mic|pause\s+mic|mute\s+microphone)$",
    )

    CANCEL_PATTERNS = (
        r"^(?:cancel|abort|never\s*mind|nevermind|back\s+out|cancel\s+(?:that|this|command|operation)|cancel\s+karo|roko)$",
    )

    FORGET_PATTERNS = (
        r"\b(?:forget\s+this\s+conversation|forget\s+conversation|clear\s+conversation|clear\s+context|bhool\s+jao)\b",
    )

    FRESH_PATTERNS = (
        r"\b(?:start\s+fresh|new\s+conversation|fresh\s+conversation|nayi\s+conversation\s+shuru\s+karo|nayi\s+chat)\b",
    )

    DELETE_PREFIX_RE = re.compile(
        r"^(?:delete|remove|erase|drop|hatao|hata\s+do|nikal\s+do)\b\s*(.*)$",
        re.I,
    )

    EDIT_PREFIX_RE = re.compile(
        r"^(?:edit|update|modify|change|rename)\b\s*(.*)$",
        re.I,
    )

    REWATCH_RE = re.compile(
        r"^(?:rewatch|re-watch|i\s+rewatched|start\s+rewatch(?:\s+(?:of|for))?|watch\s+again)\s+(.+)$",
        re.I,
    )

    MARK_STATUS_RE = re.compile(
        r"^(?:mark|set)\s+(.+?)\s+(?:as\s+)?(watched|unwatched|watching|pending|plan\s+to\s+watch|completed)\b",
        re.I,
    )

    WATCHED_STATEMENT_RE = re.compile(
        r"^(?:i\s+(?:have\s+)?watched|i\s+finished|finished)\s+(.+)$",
        re.I,
    )

    ADD_PREFIX_RE = re.compile(
        r"^(?:add|import|i\s+want\s+to\s+add|put)\b\s*(.*)$",
        re.I,
    )

    SEARCH_PREFIX_RE = re.compile(
        r"^(?:search(?:\s+for)?|find|look\s+up|lookup|who\s+(?:directed|starred|acted|is\s+in)|what\s+is|tell\s+me\s+about|when\s+did|how\s+long\s+is|runtime\s+of)\b\s*(.*)$",
        re.I,
    )

    @classmethod
    def normalize_text(cls, text: str) -> str:
        s = (text or "").strip()
        s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
        s = re.sub(r"\s+", " ", s).strip()
        return s

    @classmethod
    def strip_wake_and_polite(cls, text: str) -> str:
        s = cls.normalize_text(text)
        for _ in range(3):
            nxt = cls.WAKE_PREFIX_RE.sub("", s).strip()
            if nxt == s:
                break
            s = nxt
        return s.strip(" .!?,;:")

    @classmethod
    def _extract_media_type_and_clean(cls, raw_target: str, action: str) -> tuple[str, str | None, dict[str, Any]]:
        t = raw_target.strip(" .!?")
        meta: dict[str, Any] = {}
        low = t.lower()

        # Detect "all <franchise> movies/series"
        all_m = re.match(r"^all\s+(.+?)(?:\s+(movies?|films?|series|shows?|anime))?$", low, re.I)
        if all_m:
            meta["bulk_all"] = True

        # Detect "this movie" / "this series" / "this show"
        if re.match(r"^(?:this|current)\s+(?:movie|film|series|show|tv\s+show|anime|title)(?:\s+from\s+(?:my\s+)?library)?$", low):
            meta["contextual_this"] = True

        # Detect destination/source phrases
        if re.search(r"\b(?:to|in|into)\s+(?:my\s+)?watchlist\b", low):
            meta["in_watchlist"] = True
        if re.search(r"\b(?:to|in|into)\s+(?:my\s+)?pending\b", low):
            meta["in_pending"] = True

        # Strip trailing location phrases ("from my library", "from watchlist", "to my library", "to watchlist", etc.)
        t = re.sub(
            r"\s+(?:from|to|in|into|on)\s+(?:my\s+)?(?:movie\s+|series\s+|tv\s+)?(?:library|watchlist|pending|history|collection)\b.*$",
            "",
            t,
            flags=re.I,
        ).strip()

        # Detect explicit media type
        media_type: str | None = None
        if re.search(r"\b(?:anime)\b", t, re.I):
            media_type = "anime"
        elif re.search(r"\b(?:web\s*series|tv\s*series|tv\s*show|series|show|shows)\b", t, re.I):
            media_type = "series"
        elif re.search(r"\b(?:movie|movies|film|films)\b", t, re.I):
            media_type = "movie"

        # Strip leading articles / media-type nouns ("the movie ", "movie ", "series ")
        t = re.sub(r"^(?:the\s+)?(?:movie|film|web\s*series|tv\s*series|tv\s*show|series|show|anime)\s+", "", t, flags=re.I).strip()
        # Strip trailing media-type nouns when not part of a known title (e.g. "all marvel movies" -> "marvel")
        if meta.get("bulk_all"):
            t = re.sub(r"^all\s+", "", t, flags=re.I).strip()
            t = re.sub(r"\s+(?:movies?|films?|series|shows?|anime)$", "", t, flags=re.I).strip()
        else:
            t = re.sub(r"\s+(?:movie|film|web\s*series|tv\s*series|tv\s*show|series|show|anime)$", "", t, flags=re.I).strip()

        return t.strip(" .!?"), media_type, meta

    @classmethod
    def route(cls, raw_transcript: str, has_pending: bool = False) -> CommandRouteResult:
        """Deterministically route transcript according to strict priority 1..8."""
        norm = cls.normalize_text(raw_transcript)
        stripped = cls.strip_wake_and_polite(norm)
        low = stripped.lower()

        # Priority 1: EXIT / STOP / CANCEL / CONVERSATION RESET
        for pat in cls.STOP_LISTENING_PATTERNS:
            if re.match(pat, low, re.I):
                return CommandRouteResult(
                    priority=1,
                    intent="STOP_LISTENING",
                    raw_transcript=raw_transcript,
                    normalized_text=stripped,
                    confidence=1.0,
                )

        for pat in cls.EXIT_PATTERNS:
            if re.match(pat, low, re.I):
                return CommandRouteResult(
                    priority=1,
                    intent="EXIT",
                    raw_transcript=raw_transcript,
                    normalized_text=stripped,
                    confidence=1.0,
                )

        for pat in cls.CANCEL_PATTERNS:
            if re.match(pat, low, re.I):
                return CommandRouteResult(
                    priority=1,
                    intent="CANCEL",
                    raw_transcript=raw_transcript,
                    normalized_text=stripped,
                    confidence=1.0,
                )

        for pat in cls.FORGET_PATTERNS:
            if re.search(pat, low, re.I):
                return CommandRouteResult(
                    priority=1,
                    intent="FORGET_CONVERSATION",
                    raw_transcript=raw_transcript,
                    normalized_text=stripped,
                    confidence=1.0,
                )

        for pat in cls.FRESH_PATTERNS:
            if re.search(pat, low, re.I):
                return CommandRouteResult(
                    priority=1,
                    intent="NEW_CONVERSATION",
                    raw_transcript=raw_transcript,
                    normalized_text=stripped,
                    confidence=1.0,
                )

        # Priority 2: DELETE / REMOVE (NEVER falls back to ADD)
        del_m = cls.DELETE_PREFIX_RE.match(stripped)
        if del_m:
            rest = del_m.group(1).strip()
            entity, mtype, meta = cls._extract_media_type_and_clean(rest, "delete")
            return CommandRouteResult(
                priority=2,
                intent="DELETE",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confirmation_required=True,
                confidence=1.0,
                metadata=meta,
            )

        # Priority 3: EDIT / UPDATE
        edit_m = cls.EDIT_PREFIX_RE.match(stripped)
        if edit_m:
            rest = edit_m.group(1).strip()
            entity, mtype, meta = cls._extract_media_type_and_clean(rest, "edit")
            return CommandRouteResult(
                priority=3,
                intent="EDIT",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.95,
                metadata=meta,
            )

        # Priority 4: REWATCH
        rw_m = cls.REWATCH_RE.match(stripped)
        if rw_m or re.search(r"\b(?:to\s+rewatch)\b", low):
            raw_target = rw_m.group(1) if rw_m else stripped
            entity, mtype, meta = cls._extract_media_type_and_clean(raw_target, "rewatch")
            return CommandRouteResult(
                priority=4,
                intent="REWATCH",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.95,
                metadata=meta,
            )

        # Priority 5: MARK WATCHED / UNWATCHED
        mk_m = cls.MARK_STATUS_RE.match(stripped)
        if mk_m:
            raw_target = mk_m.group(1).strip()
            target_status = mk_m.group(2).strip().lower().replace(" ", "_")
            if target_status == "completed":
                target_status = "watched"
            entity, mtype, meta = cls._extract_media_type_and_clean(raw_target, "mark")
            meta["target_status"] = target_status
            intent = "MARK_UNWATCHED" if target_status == "unwatched" else "MARK_WATCHED"
            return CommandRouteResult(
                priority=5,
                intent=intent,
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.95,
                metadata=meta,
            )

        ws_m = cls.WATCHED_STATEMENT_RE.match(stripped)
        if ws_m and not has_pending:
            entity, mtype, meta = cls._extract_media_type_and_clean(ws_m.group(1), "watched")
            meta["target_status"] = "watched"
            return CommandRouteResult(
                priority=5,
                intent="MARK_WATCHED",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.9,
                metadata=meta,
            )

        # Priority 6: ADD
        add_m = cls.ADD_PREFIX_RE.match(stripped)
        if add_m:
            rest = add_m.group(1).strip()
            entity, mtype, meta = cls._extract_media_type_and_clean(rest, "add")
            return CommandRouteResult(
                priority=6,
                intent="ADD",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.95,
                metadata=meta,
            )

        # Priority 7: SEARCH / INFORMATION
        srch_m = cls.SEARCH_PREFIX_RE.match(stripped)
        if srch_m:
            rest = srch_m.group(1).strip()
            entity, mtype, meta = cls._extract_media_type_and_clean(rest, "search")
            return CommandRouteResult(
                priority=7,
                intent="SEARCH",
                raw_transcript=raw_transcript,
                normalized_text=stripped,
                entity_query=entity or None,
                media_type=mtype,
                confidence=0.9,
                metadata=meta,
            )

        # Priority 8: GENERAL CONVERSATION
        return CommandRouteResult(
            priority=8,
            intent="CONVERSATION",
            raw_transcript=raw_transcript,
            normalized_text=stripped,
            execution_status="routed_to_conversation",
            confidence=0.8,
        )
