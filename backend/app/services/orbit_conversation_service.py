"""OrbitConversationService: Explicit state-machine conversation handler, Exit/Abort/Reset, & Yes/No resolution."""
from __future__ import annotations

import re
from typing import Any

from app.services.content_identification_service import ContentIdentificationService
from app.services.conversation_command_service import ConversationCommandService
from app.services.conversation_context_service import ConversationContextService
from app.services.conversation_state_service import (
    ConversationState,
    ConversationStateService,
    PendingQuestionContext,
)
from app.services.episode_tracking_service import EpisodeTrackingService
from app.services.franchise_recognition_service import FranchiseRecognitionService
from app.services.intent_detection_service import IntentDetectionService
from app.services.metadata_reconciler import MetadataReconciler
from app.services.metadata_researcher import MetadataResearcher
from app.services.season_detection_service import SeasonDetectionService
from app.services.title_resolution_service import TitleResolutionService
from app.services.watch_status_service import WatchStatusService
from app.services.watchlist_service import WatchlistService


class OrbitConversationService:
    """State-machine-driven conversation orchestrator for ORBIT."""

    def __init__(
        self,
        title_res: TitleResolutionService,
        identifier: ContentIdentificationService,
        season_det: SeasonDetectionService,
        watchlist: WatchlistService,
        watch_status: WatchStatusService,
        researcher: MetadataResearcher,
        reconciler: MetadataReconciler,
        state_svc: ConversationStateService | None = None,
        context_svc: ConversationContextService | None = None,
        cmd_svc: ConversationCommandService | None = None,
        provider_svc: Any | None = None,
    ):
        self.title_res = title_res
        self.identifier = identifier
        self.season_det = season_det
        self.watchlist = watchlist
        self.watch_status = watch_status
        self.researcher = researcher
        self.reconciler = reconciler
        self.state_svc = state_svc or ConversationStateService()
        self.context_svc = context_svc or ConversationContextService(watchlist.db)
        self.cmd_svc = cmd_svc or ConversationCommandService(self.state_svc, self.context_svc)
        self.provider_svc = provider_svc
        self.intent_svc = IntentDetectionService

    def has_pending(self, conversation_id: int | None) -> bool:
        return self.state_svc.get_pending(conversation_id) is not None

    def remember_context(self, conversation_id: int | None, key: str, value: Any) -> None:
        self.context_svc.set_context_value(conversation_id, key, value)

    def get_context(self, conversation_id: int | None) -> dict[str, Any]:
        return self.context_svc.get_context(conversation_id)

    def migrate_pending_state(self, old_conv_id: int | None, new_conv_id: int) -> None:
        self.state_svc.migrate_pending(old_conv_id, new_conv_id)

    def handle_add_or_followup(
        self,
        text: str,
        conversation_id: int | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any] | None:
        clean = self.season_det.normalize_season_speech(text.strip())
        low = clean.lower()

        # 0. Control commands (Exit, Abort, Forget Conversation, Start Fresh) ALWAYS take priority
        ctrl = self.intent_svc.classify_control_command(clean)
        if ctrl:
            return self.cmd_svc.execute_command(ctrl, conversation_id=conversation_id, user_id=user_id)

        pending = self.state_svc.get_pending(conversation_id)

        # 1. Handle active pending question using explicit state + expected_answer_type
        if pending:
            kind = pending.intent
            payload = pending.payload
            yn = self.intent_svc.classify_yes_no(clean)

            if kind == "confirm_title_spelling":
                cands = payload.get("candidates") or []
                chosen: dict[str, Any] | None = None
                if yn == "yes":
                    chosen = cands[0] if cands else None
                    if not chosen:
                        self.state_svc.clear_pending(conversation_id)
                        return self._process_identified_title(
                            payload["suggested_title"],
                            year=pending.release_year,
                            intent=payload.get("next_intent", "ask_status"),
                            conversation_id=conversation_id,
                            user_id=user_id,
                        )
                elif yn == "no" or re.search(r"\b(?:none|neither|no\s+one)\b", low):
                    self.state_svc.clear_pending(conversation_id)
                    return {"reply": "Got it, Boss. Please repeat or type the exact title you want.", "action_taken": "clarify_title", "data": {}}
                elif cands:
                    ord_map = {"first": 1, "one": 1, "second": 2, "two": 2, "third": 3, "three": 3, "fourth": 4, "four": 4}
                    num_m = re.search(r"\b([1-4])\b", low)
                    if num_m and int(num_m.group(1)) <= len(cands):
                        chosen = cands[int(num_m.group(1)) - 1]
                    if not chosen:
                        for word, idx in ord_map.items():
                            if re.search(rf"\b{word}\b", low) and idx <= len(cands):
                                chosen = cands[idx - 1]
                                break
                    if not chosen:
                        ym = re.search(r"\b(19\d{2}|20\d{2})\b", low)
                        if ym:
                            chosen = next((c for c in cands if c.get("release_year") == int(ym.group(1))), None)
                    if not chosen:
                        # Match user-spoken title against candidate titles
                        best_cand_sim = 0.0
                        for c in cands:
                            csim = TitleResolutionService.similarity(clean, c.get("title") or "")
                            if csim > best_cand_sim:
                                best_cand_sim = csim
                                chosen = c
                        if best_cand_sim < 0.60:
                            chosen = None

                if chosen is not None:
                    self.state_svc.clear_pending(conversation_id)
                    if chosen.get("external_id") and chosen.get("media_type"):
                        existing = self.watchlist.find_existing(chosen["title"], release_year=chosen.get("release_year"), user_id=user_id)
                        if existing:
                            return self._process_identified_title(
                                chosen["title"],
                                year=chosen.get("release_year"),
                                intent=payload.get("next_intent", "ask_status"),
                                conversation_id=conversation_id,
                                user_id=user_id,
                            )
                        return self._proceed_with_candidate(
                            chosen,
                            intent=payload.get("next_intent", "ask_status"),
                            conversation_id=conversation_id,
                            user_id=user_id,
                        )
                    return self._process_identified_title(
                        chosen["title"],
                        year=chosen.get("release_year") or pending.release_year,
                        intent=payload.get("next_intent", "ask_status"),
                        conversation_id=conversation_id,
                        user_id=user_id,
                    )
                return {"reply": pending.question, "action_taken": "confirm_title_spelling", "data": payload}

            if kind == "choose_content_type":
                chosen_type = "movie" if any(w in low for w in ("movie", "film")) else ("series" if any(w in low for w in ("series", "tv", "show")) else None)
                if not chosen_type:
                    return {"reply": "Please tell me whether you mean the movie or the TV series, Boss.", "action_taken": "clarify_content_type", "data": {"candidates": payload["candidates"]}}
                chosen = next((c for c in payload["candidates"] if c["media_type"] == chosen_type), payload["candidates"][0])
                self.state_svc.clear_pending(conversation_id)
                return self._proceed_with_candidate(chosen, intent=payload.get("next_intent", "ask_status"), conversation_id=conversation_id, user_id=user_id)

            if kind == "choose_candidate":
                cands = payload["candidates"]
                ym = re.search(r"\b(19\d{2}|20\d{2})\b", low)
                chosen = next((c for c in cands if ym and c.get("release_year") == int(ym.group(1))), None)
                if not chosen:
                    num_m = re.search(r"\b([1-4])\b", low)
                    if num_m and int(num_m.group(1)) <= len(cands):
                        chosen = cands[int(num_m.group(1)) - 1]
                if not chosen:
                    return {"reply": f"Please specify the release year or option number (1-{len(cands)}), Boss.", "action_taken": "clarify_candidate", "data": {"candidates": cands}}
                self.state_svc.clear_pending(conversation_id)
                return self._proceed_with_candidate(chosen, intent=payload.get("next_intent", "ask_status"), conversation_id=conversation_id, user_id=user_id)

            # Movie: WAITING_FOR_VIEWING_STATUS (expected_answer_type = "yes_no")
            if kind == "ask_movie_watched":
                meta = payload["metadata"]
                yr_str = f" ({meta['release_year']})" if meta.get("release_year") else ""
                if "rewatch" in low or "again" in low or "watch it again" in low:
                    q_txt = f"I'll log a rewatch session for {meta['title']}{yr_str} while preserving prior history. Shall I proceed, Boss?"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="confirm_commit_movie",
                            title=meta["title"],
                            media_type="movie",
                            release_year=meta.get("release_year"),
                            question=q_txt,
                            expected_answer_type="confirmation",
                            proposed_operation="add_movie_rewatch",
                            payload={"metadata": meta, "watched": True, "rewatch": True},
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "confirm_commit_movie", "data": {"metadata": meta, "watched": True, "rewatch": True}}
                if yn == "yes":
                    q_txt = f"I'll add {meta['title']}{yr_str} to your Watched list, Boss. Shall I proceed?"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="confirm_commit_movie",
                            title=meta["title"],
                            media_type="movie",
                            release_year=meta.get("release_year"),
                            question=q_txt,
                            expected_answer_type="confirmation",
                            proposed_operation="add_movie_watched",
                            payload={"metadata": meta, "watched": True, "rewatch": False},
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "confirm_commit_movie", "data": {"metadata": meta, "watched": True}}
                if yn == "no":
                    q_txt = f"I'll add {meta['title']}{yr_str} to your Watchlist, Boss. Shall I proceed?"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="confirm_commit_movie",
                            title=meta["title"],
                            media_type="movie",
                            release_year=meta.get("release_year"),
                            question=q_txt,
                            expected_answer_type="confirmation",
                            proposed_operation="add_movie_watchlist",
                            payload={"metadata": meta, "watched": False, "rewatch": False},
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "confirm_commit_movie", "data": {"metadata": meta, "watched": False}}
                # Unclear -> keep the pending state active and re-ask cleanly!
                return {"reply": pending.question, "action_taken": "ask_movie_watched", "data": {"metadata": meta}}

            # Movie: WAITING_FOR_CONFIRMATION (expected_answer_type = "confirmation")
            if kind == "confirm_commit_movie":
                if yn == "yes":
                    self.state_svc.set_state(ConversationState.EXECUTING_ACTION)
                    self.state_svc.clear_pending(conversation_id)
                    res = self.watch_status.add_movie_with_status(
                        payload["metadata"],
                        watched=payload["watched"],
                        rewatch=payload.get("rewatch", False),
                        user_id=user_id,
                    )
                    tname = res["title"]["title"]
                    if payload.get("rewatch"):
                        msg = f"Done, Boss. Logged a rewatch session for {tname} and preserved your prior history."
                    elif payload["watched"]:
                        msg = f"Done, Boss. {tname} is now in your Watched list."
                    else:
                        msg = f"Done, Boss. {tname} has been added to your Watchlist."
                    return {"reply": msg, "action_taken": res["status"], "data": res}
                if yn == "no":
                    self.state_svc.clear_pending(conversation_id)
                    return {"reply": "Understood, Boss. Cancelled without changing your database.", "action_taken": "cancelled", "data": {}}
                return {"reply": pending.question, "action_taken": "confirm_commit_movie", "data": payload}

            # Series: WAITING_FOR_VIEWING_STATUS (expected_answer_type = "yes_no")
            if kind == "ask_series_entire_watched":
                meta = payload["metadata"]
                released_nums = payload["released_numbers"]
                upcoming_nums = payload["upcoming_numbers"]
                if yn == "yes":
                    q_txt = f"I'll mark all {len(released_nums)} released seasons (and their released episodes) of {meta['title']} as Watched. Shall I proceed, Boss?"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="confirm_commit_series",
                            title=meta["title"],
                            media_type="series",
                            release_year=meta.get("release_year"),
                            question=q_txt,
                            expected_answer_type="confirmation",
                            proposed_operation="add_series_all_watched",
                            payload={
                                "metadata": meta,
                                "watched_seasons": released_nums,
                                "watching_seasons": [],
                                "pending_seasons": [],
                                "upcoming_seasons": upcoming_nums,
                            },
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "confirm_commit_series", "data": {"watched_seasons": released_nums, "pending_seasons": [], "upcoming_seasons": upcoming_nums}}
                if yn == "no":
                    # User might say "No, only the first three seasons" in one breath!
                    parsed = self.season_det.parse_watched_seasons_answer(clean, released_nums)
                    if not parsed.get("unclear") and (parsed["watched_seasons"] or parsed["watching_seasons"] or "none" in low):
                        return self._propose_series_plan(meta, parsed, upcoming_nums, conversation_id)
                    q_txt = f"Which seasons of {meta['title']} have you watched, Boss? (Available released seasons: 1–{max(released_nums) if released_nums else 1})"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_SEASON_SELECTION,
                            intent="ask_which_seasons_watched",
                            title=meta["title"],
                            media_type="series",
                            release_year=meta.get("release_year"),
                            question=q_txt,
                            expected_answer_type="season_selection",
                            payload={"metadata": meta, "released_numbers": released_nums, "upcoming_numbers": upcoming_nums},
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "ask_which_seasons_watched", "data": {"released_seasons": released_nums}}
                # Direct season answer without explicit "No"
                parsed = self.season_det.parse_watched_seasons_answer(clean, released_nums)
                if not parsed.get("unclear"):
                    return self._propose_series_plan(meta, parsed, upcoming_nums, conversation_id)
                return {"reply": pending.question, "action_taken": "ask_series_entire_watched", "data": {}}

            # Series: WAITING_FOR_SEASON_SELECTION
            if kind == "ask_which_seasons_watched":
                meta = payload["metadata"]
                released_nums = payload["released_numbers"]
                upcoming_nums = payload["upcoming_numbers"]
                parsed = self.season_det.parse_watched_seasons_answer(clean, released_nums)
                if parsed.get("unclear"):
                    return {"reply": pending.question, "action_taken": "ask_which_seasons_watched", "data": {"released_seasons": released_nums}}
                return self._propose_series_plan(meta, parsed, upcoming_nums, conversation_id)

            # Series: WAITING_FOR_CONFIRMATION
            if kind == "confirm_commit_series":
                if yn == "yes":
                    self.state_svc.set_state(ConversationState.EXECUTING_ACTION)
                    self.state_svc.clear_pending(conversation_id)
                    res = self.watch_status.apply_series_season_plan(
                        metadata=payload["metadata"],
                        watched_seasons=payload["watched_seasons"],
                        pending_seasons=payload["pending_seasons"],
                        watching_seasons=payload.get("watching_seasons", []),
                        upcoming_seasons=payload.get("upcoming_seasons", []),
                        user_id=user_id,
                    )
                    tname = res["title"]["title"]
                    return {
                        "reply": f"Done, Boss. Updated {tname} (Watched seasons: {res['watched_seasons'] or 'none'}, Pending seasons: {res['pending_seasons'] or 'none'}).",
                        "action_taken": "series_updated",
                        "data": res,
                    }
                if yn == "no":
                    self.state_svc.clear_pending(conversation_id)
                    return {"reply": "Understood, Boss. Cancelled without changing your database.", "action_taken": "cancelled", "data": {}}
                return {"reply": pending.question, "action_taken": "confirm_commit_series", "data": payload}

            if kind == "confirm_rewatch":
                if yn == "yes":
                    self.state_svc.set_state(ConversationState.EXECUTING_ACTION)
                    self.state_svc.clear_pending(conversation_id)
                    res = self.watchlist.mark_as_watched(payload["title_id"], confirm_rewatch=True, user_id=user_id)
                    return {"reply": f"Logged a new rewatch session for {pending.title}, Boss.", "action_taken": "add_rewatch", "data": res}
                if yn == "no":
                    self.state_svc.clear_pending(conversation_id)
                    return {"reply": "Okay, Boss. Keeping your existing viewing history as is.", "action_taken": "cancelled", "data": {}}
                return {"reply": pending.question, "action_taken": "confirm_rewatch", "data": payload}

            if kind == "franchise_scope":
                fr = payload["franchise"]
                include_spin = any(w in low for w in ("spin", "spinoff", "both", "all", "include", "hobbs", "yes"))
                main_only = any(w in low for w in ("main", "only", "exclude", "no")) and not include_spin
                if not include_spin and not main_only:
                    return {"reply": pending.question, "action_taken": "franchise_scope", "data": payload}
                titles = list(fr["titles"]) + (list(fr.get("spinoffs", [])) if include_spin else [])
                q_txt = f"Got it, Boss ({len(titles)} {fr['name']} movies). Have you watched all {len(titles)} of them?"
                self.state_svc.set_pending(
                    conversation_id,
                    PendingQuestionContext(
                        state=ConversationState.WAITING_FOR_VIEWING_STATUS,
                        intent="franchise_watched",
                        title=fr["name"],
                        media_type="movie",
                        question=q_txt,
                        expected_answer_type="yes_no",
                        payload={"franchise_name": fr["name"], "titles": titles},
                    ),
                )
                return {"reply": q_txt, "action_taken": "franchise_watched", "data": {"franchise": fr["name"], "count": len(titles)}}

            if kind == "franchise_watched":
                fname = payload["franchise_name"]
                titles = payload["titles"]
                if yn == "yes":
                    self.state_svc.set_state(ConversationState.EXECUTING_ACTION)
                    self.state_svc.clear_pending(conversation_id)
                    res = FranchiseRecognitionService.bulk_add_franchise(
                        fname, titles, watched=True, watch_status=self.watch_status, provider_svc=self.provider_svc, user_id=user_id
                    )
                    return {
                        "reply": f"Done, Boss! Added/updated {res['total']} {fname} movies and marked them Watched ({res['added_count']} new, {res['existing_count']} existing preserved).",
                        "action_taken": "franchise_bulk_added",
                        "data": res,
                    }
                if yn == "no":
                    q_txt = f"Understood, Boss. Should I add all {len(titles)} {fname} movies to your Watchlist instead?"
                    self.state_svc.set_pending(
                        conversation_id,
                        PendingQuestionContext(
                            state=ConversationState.WAITING_FOR_CONFIRMATION,
                            intent="franchise_watchlist",
                            title=fname,
                            media_type="movie",
                            question=q_txt,
                            expected_answer_type="yes_no",
                            payload={"franchise_name": fname, "titles": titles},
                        ),
                    )
                    return {"reply": q_txt, "action_taken": "franchise_watchlist", "data": {"franchise": fname, "count": len(titles)}}
                return {"reply": pending.question, "action_taken": "franchise_watched", "data": payload}

            if kind == "franchise_watchlist":
                fname = payload["franchise_name"]
                titles = payload["titles"]
                if yn == "yes":
                    self.state_svc.set_state(ConversationState.EXECUTING_ACTION)
                    self.state_svc.clear_pending(conversation_id)
                    res = FranchiseRecognitionService.bulk_add_franchise(
                        fname, titles, watched=False, watch_status=self.watch_status, provider_svc=self.provider_svc, user_id=user_id
                    )
                    return {
                        "reply": f"Done, Boss! Added {res['added_count']} {fname} movies to your Watchlist ({res['existing_count']} existing preserved).",
                        "action_taken": "franchise_bulk_added",
                        "data": res,
                    }
                if yn == "no":
                    self.state_svc.clear_pending(conversation_id)
                    return {"reply": "Cancelled franchise addition, Boss.", "action_taken": "cancelled", "data": {}}
                return {"reply": pending.question, "action_taken": "franchise_watchlist", "data": payload}

        # 2. Contextual follow-up: "Which one has the most seasons?"
        ctx = self.get_context(conversation_id)
        if re.search(r"\bwhich\s+one\b.*\bmost\s+seasons\b", low) and ctx.get("last_series_list"):
            ranked = sorted(ctx["last_series_list"], key=lambda s: s.get("season_count", 0), reverse=True)
            top = ranked[0]
            return {
                "reply": f"Out of those, {top['title']} has the most seasons ({top.get('season_count', 0)} seasons), Boss.",
                "action_taken": "contextual_followup",
                "data": {"top_series": top},
            }

        # 3. Detect explicit intents from fresh utterance
        cleaned_no_wake = re.sub(r"^(?:yo\s+orbit|hey\s+orbit|orbit|please|can\s+you|could\s+you)[,:\s]+", "", clean, flags=re.I).strip()
        low_nw = cleaned_no_wake.lower()

        fr = FranchiseRecognitionService.detect_franchise(clean)
        if fr is not None:
            if fr.get("scope_question"):
                q_txt = fr["scope_question"]
                self.state_svc.set_pending(
                    conversation_id,
                    PendingQuestionContext(
                        state=ConversationState.WAITING_FOR_CONFIRMATION,
                        intent="franchise_scope",
                        title=fr["name"],
                        media_type="movie",
                        question=q_txt,
                        expected_answer_type="disambiguation",
                        payload={"franchise": fr},
                    ),
                )
                return {"reply": q_txt, "action_taken": "franchise_scope", "data": {"franchise": fr["name"]}}
            titles = fr["titles"]
            q_txt = f"Do you want to add all {len(titles)} {fr['name']} movies? Have you watched all of them?"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_VIEWING_STATUS,
                    intent="franchise_watched",
                    title=fr["name"],
                    media_type="movie",
                    question=q_txt,
                    expected_answer_type="yes_no",
                    payload={"franchise_name": fr["name"], "titles": titles},
                ),
            )
            return {"reply": q_txt, "action_taken": "franchise_watched", "data": {"franchise": fr["name"], "count": len(titles)}}

        if re.search(r"\b(?:move|put|add)\b.+\bto\s+pending\b", low_nw):
            title_q, year = self.title_res.extract_title(cleaned_no_wake)
            return self._handle_move_to_pending(title_q, year, user_id)

        if re.search(r"\b(?:to\s+rewatch|rewatch)\b", low_nw) and not low_nw.startswith(("show ", "my most ")):
            title_q, year = self.title_res.extract_title(cleaned_no_wake)
            return self._handle_rewatch_intent(title_q, year, user_id)

        if re.search(r"\b(?:mark\s+.+\s+as\s+watched|add\s+.+\s+to\s+watched)\b", low_nw):
            title_q, year = self.title_res.extract_title(cleaned_no_wake)
            return self._handle_explicit_watched(title_q, year, conversation_id, user_id)

        if re.match(r"^(?:add|import|i\s+want\s+to\s+add)\s+", low_nw) and not re.search(r"\b(?:delete|remove)\b", low_nw):
            title_q, year = self.title_res.extract_title(re.sub(r"^i\s+want\s+to\s+", "", cleaned_no_wake, flags=re.I))
            if not title_q:
                return {"reply": "Tell me which movie or series you want to add, Boss.", "action_taken": "clarify_title", "data": {}}
            return self._process_title_query(title_q, year=year, intent="ask_status", conversation_id=conversation_id, user_id=user_id)

        return None

    def _propose_series_plan(
        self,
        meta: dict[str, Any],
        parsed: dict[str, Any],
        upcoming_nums: list[int],
        conversation_id: int | None,
    ) -> dict[str, Any]:
        w_s = parsed["watched_seasons"]
        cur_s = parsed.get("watching_seasons", [])
        p_s = parsed["pending_seasons"]
        parts = []
        if w_s:
            parts.append(f"mark seasons {', '.join(map(str, w_s))} as Watched")
        if cur_s:
            parts.append(f"mark season {', '.join(map(str, cur_s))} as Currently Watching")
        if p_s:
            parts.append(f"put seasons {', '.join(map(str, p_s))} in Pending")
        if upcoming_nums:
            parts.append(f"keep upcoming season(s) {', '.join(map(str, upcoming_nums))} as Upcoming")
        summary = " and ".join(parts) if parts else "save the series"
        q_txt = f"I'll {summary}. Shall I proceed, Boss?"
        self.state_svc.set_pending(
            conversation_id,
            PendingQuestionContext(
                state=ConversationState.WAITING_FOR_CONFIRMATION,
                intent="confirm_commit_series",
                title=meta["title"],
                media_type="series",
                release_year=meta.get("release_year"),
                question=q_txt,
                expected_answer_type="confirmation",
                proposed_operation="apply_series_season_plan",
                payload={
                    "metadata": meta,
                    "watched_seasons": w_s,
                    "watching_seasons": cur_s,
                    "pending_seasons": p_s,
                    "upcoming_seasons": upcoming_nums,
                },
            ),
        )
        return {
            "reply": q_txt,
            "action_taken": "confirm_commit_series",
            "data": {"watched_seasons": w_s, "watching_seasons": cur_s, "pending_seasons": p_s, "upcoming_seasons": upcoming_nums},
        }

    def _process_title_query(
        self,
        title_q: str,
        year: int | None,
        intent: str,
        conversation_id: int | None,
        user_id: int | None,
    ) -> dict[str, Any]:
        spelling = self.title_res.resolve_title_spelling(title_q, year=year)
        if spelling["status"] == "provider_unavailable":
            return {"reply": "Boss, I can't reach TMDB metadata right now. Please check your connection and retry.", "action_taken": "provider_unavailable", "data": spelling}
        if spelling["status"] == "not_found":
            return {"reply": f"Boss, I couldn't find '{title_q}'. Could you repeat or clarify the exact title?", "action_taken": "title_not_found", "data": {"query": title_q}}
        if spelling["status"] == "needs_clarification" or spelling.get("corrected"):
            cands = spelling.get("candidates") or []
            suggested = spelling["resolved_title"]
            exact_like = bool(cands) and (cands[0].get("title") or "").strip().lower() == title_q.strip().lower()
            second_conf = float(cands[1].get("match_confidence") or 0.0) if len(cands) > 1 else 0.0
            if len(cands) > 1 and not exact_like and (
                float(spelling.get("confidence") or 0.0) < 0.86 or second_conf >= 0.70
            ):
                opts = ", ".join(
                    f"{i+1}) {c['title']} ({c.get('release_year') or 'N/A'}) [{c.get('media_type', 'title')}]"
                    for i, c in enumerate(cands[:3])
                )
                q_txt = f"Boss, I might have misheard '{title_q}'. Did you mean: {opts}? Say the number or name (or 'yes' for {cands[0]['title']})."
                exp_type = "disambiguation"
            else:
                q_txt = f"Boss, did you mean {suggested}?"
                exp_type = "yes_no"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_CONFIRMATION,
                    intent="confirm_title_spelling",
                    title=suggested,
                    release_year=year,
                    question=q_txt,
                    expected_answer_type=exp_type,
                    payload={"suggested_title": suggested, "next_intent": intent, "candidates": cands[:3]},
                ),
            )
            return {"reply": q_txt, "action_taken": "confirm_title_spelling", "data": {"query": title_q, "suggested": suggested, "candidates": cands[:3]}}
        return self._process_identified_title(spelling["resolved_title"], year=year, intent=intent, conversation_id=conversation_id, user_id=user_id)

    def _process_identified_title(
        self,
        resolved_title: str,
        year: int | None = None,
        intent: str = "ask_status",
        conversation_id: int | None = None,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        existing = self.watchlist.find_existing(resolved_title, release_year=year, user_id=user_id)
        if existing:
            if existing.get("status") == "watched":
                q_txt = f"Boss, {existing['title']} is already in your collection as Watched. Do you want to add a rewatch session?"
                self.state_svc.set_pending(
                    conversation_id,
                    PendingQuestionContext(
                        state=ConversationState.WAITING_FOR_CONFIRMATION,
                        intent="confirm_rewatch",
                        title=existing["title"],
                        media_type=existing.get("media_type"),
                        release_year=existing.get("release_year"),
                        question=q_txt,
                        expected_answer_type="yes_no",
                        payload={"title_id": existing["id"], "title": existing["title"]},
                    ),
                )
                return {"reply": q_txt, "action_taken": "confirm_rewatch", "data": {"title": existing}}
            return {"reply": f"Boss, {existing['title']} is already in your library (status: {existing.get('status')}).", "action_taken": "already_in_library", "data": {"title": existing}}

        ident = self.identifier.identify(resolved_title, year=year)
        if ident["status"] == "provider_unavailable":
            return {"reply": "Boss, I couldn't retrieve external metadata from TMDB right now. Please retry.", "action_taken": "provider_unavailable", "data": ident}
        if ident["status"] == "not_found":
            return {"reply": f"Boss, I couldn't find '{resolved_title}' on TMDB. Please repeat or clarify the title.", "action_taken": "title_not_found", "data": ident}
        if ident["status"] == "ambiguous_type":
            q_txt = f"Boss, I found both a movie and a series named {resolved_title}. Which one do you mean?"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_CONFIRMATION,
                    intent="choose_content_type",
                    title=resolved_title,
                    question=q_txt,
                    expected_answer_type="disambiguation",
                    payload={"candidates": ident["candidates"], "next_intent": intent},
                ),
            )
            return {"reply": q_txt, "action_taken": "clarify_content_type", "data": ident}
        if ident["status"] == "ambiguous_candidates":
            opts = ", ".join(f"{i+1}) {c['title']} ({c.get('release_year') or 'N/A'})" for i, c in enumerate(ident["candidates"]))
            q_txt = f"Boss, I found multiple matching titles: {opts}. Which one do you mean?"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_CONFIRMATION,
                    intent="choose_candidate",
                    title=resolved_title,
                    question=q_txt,
                    expected_answer_type="disambiguation",
                    payload={"candidates": ident["candidates"], "next_intent": intent},
                ),
            )
            return {"reply": q_txt, "action_taken": "clarify_candidate", "data": ident}

        return self._proceed_with_candidate(ident["selected"], intent=intent, conversation_id=conversation_id, user_id=user_id)

    def _proceed_with_candidate(
        self,
        candidate: dict[str, Any],
        intent: str,
        conversation_id: int | None,
        user_id: int | None,
    ) -> dict[str, Any]:
        mtype = candidate["media_type"]
        ext_id = candidate["external_id"]

        if mtype == "movie":
            if self.provider_svc is not None:
                detail = self.provider_svc.fetch_candidate_details(candidate)
            else:
                detail = self.researcher.fetch_tmdb_details(ext_id, "movie")
            data = detail.get("data")
            if not detail.get("available") or not data:
                return {"reply": "Boss, I couldn't retrieve full movie details right now. Please retry.", "action_taken": "provider_unavailable", "data": detail}
            reconciled = self.reconciler.reconcile(primary=data, secondary=None)["merged"]
            yr_str = f" ({reconciled['release_year']})" if reconciled.get("release_year") else ""
            q_txt = f"Boss, I found {reconciled['title']}{yr_str}. Have you watched this movie?"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_VIEWING_STATUS,
                    intent="ask_movie_watched",
                    title=reconciled["title"],
                    media_type="movie",
                    release_year=reconciled.get("release_year"),
                    question=q_txt,
                    expected_answer_type="yes_no",
                    payload={"metadata": reconciled},
                ),
            )
            return {"reply": q_txt, "action_taken": "ask_movie_watched", "data": {"candidate": candidate, "metadata": reconciled}}

        s_info = self.season_det.inspect_series_seasons(ext_id, candidate=candidate)
        if not s_info.get("available") or not s_info.get("data"):
            return {"reply": "Boss, I couldn't retrieve season information right now. Please retry.", "action_taken": "provider_unavailable", "data": s_info}
        reconciled = self.reconciler.reconcile(primary=s_info["data"], secondary=None)["merged"]
        released = s_info["released_seasons"]
        upcoming = s_info["upcoming_seasons"]
        released_nums = [int(s["season_number"]) for s in released]
        upcoming_nums = [int(s["season_number"]) for s in upcoming]

        yr_str = f" ({reconciled['release_year']})" if reconciled.get("release_year") else ""
        if not released_nums and not upcoming_nums:
            return {
                "reply": f"Boss, I found {reconciled['title']}{yr_str}, but couldn't retrieve its season or episode list from TMDB/TVmaze right now. Please retry.",
                "action_taken": "provider_unavailable",
                "data": {"candidate": candidate},
            }
        if not released_nums and upcoming_nums:
            q_txt = f"Boss, {reconciled['title']}{yr_str} is an upcoming series with {len(upcoming_nums)} upcoming season(s) and no released seasons yet. Shall I add it to Pending?"
        else:
            upcoming_note = f" (plus {len(upcoming_nums)} upcoming)" if upcoming_nums else ""
            q_txt = f"Boss, {reconciled['title']}{yr_str} is a TV series with {len(released_nums)} released seasons{upcoming_note}. Have you watched the entire series?"
        self.state_svc.set_pending(
            conversation_id,
            PendingQuestionContext(
                state=ConversationState.WAITING_FOR_VIEWING_STATUS,
                intent="ask_series_entire_watched",
                title=reconciled["title"],
                media_type="series",
                release_year=reconciled.get("release_year"),
                question=q_txt,
                expected_answer_type="yes_no",
                payload={"metadata": reconciled, "released_numbers": released_nums, "upcoming_numbers": upcoming_nums},
            ),
        )
        return {
            "reply": q_txt,
            "action_taken": "ask_series_entire_watched",
            "data": {"candidate": candidate, "released_seasons": released, "upcoming_seasons": upcoming, "specials": s_info["specials"]},
        }

    def _handle_explicit_watched(self, title_q: str, year: int | None, conversation_id: int | None, user_id: int | None) -> dict[str, Any]:
        existing = self.watchlist.find_existing(title_q, release_year=year, user_id=user_id)
        if not existing:
            return self._process_title_query(title_q, year=year, intent="ask_status", conversation_id=conversation_id, user_id=user_id)
        if existing.get("status") == "watched":
            q_txt = f"Boss, {existing['title']} is already marked as watched. Do you want to log a rewatch?"
            self.state_svc.set_pending(
                conversation_id,
                PendingQuestionContext(
                    state=ConversationState.WAITING_FOR_CONFIRMATION,
                    intent="confirm_rewatch",
                    title=existing["title"],
                    question=q_txt,
                    expected_answer_type="yes_no",
                    payload={"title_id": existing["id"], "title": existing["title"]},
                ),
            )
            return {"reply": q_txt, "action_taken": "confirm_rewatch", "data": {"title": existing}}
        res = self.watch_status.add_movie_with_status({"title": existing["title"], "release_year": existing.get("release_year")}, watched=True, user_id=user_id)
        return {"reply": f"Marked {existing['title']} as watched, Boss.", "action_taken": "mark_as_watched", "data": res}

    def _handle_move_to_pending(self, title_q: str, year: int | None, user_id: int | None) -> dict[str, Any]:
        existing = self.watchlist.find_existing(title_q, release_year=year, user_id=user_id)
        if not existing:
            return {"reply": f"Boss, I couldn't find '{title_q}' in your library.", "action_taken": "title_not_found", "data": {}}
        updated = self.watchlist.move_to_pending(existing["id"], user_id=user_id)
        return {"reply": f"Moved {existing['title']} to your pending queue, Boss.", "action_taken": "move_to_pending", "data": {"title": updated}}

    def _handle_rewatch_intent(self, title_q: str, year: int | None, user_id: int | None) -> dict[str, Any]:
        existing = self.watchlist.find_existing(title_q, release_year=year, user_id=user_id)
        if not existing:
            return {"reply": f"Boss, I couldn't find '{title_q}' in your library to rewatch.", "action_taken": "title_not_found", "data": {}}
        res = self.watchlist.mark_as_watched(existing["id"], confirm_rewatch=True, user_id=user_id)
        return {"reply": f"Logged a rewatch session for {existing['title']}, Boss. Total watching time updated.", "action_taken": "add_rewatch", "data": res}
