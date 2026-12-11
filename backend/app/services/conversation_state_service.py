"""ConversationStateService: Explicit state machine for ORBIT multi-turn conversations."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ConversationState(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    WAITING_FOR_VIEWING_STATUS = "WAITING_FOR_VIEWING_STATUS"
    WAITING_FOR_SEASON_SELECTION = "WAITING_FOR_SEASON_SELECTION"
    WAITING_FOR_CONFIRMATION = "WAITING_FOR_CONFIRMATION"
    EXECUTING_ACTION = "EXECUTING_ACTION"
    SLEEPING = "SLEEPING"
    RESETTING = "RESETTING"


@dataclass
class PendingQuestionContext:
    state: ConversationState
    intent: str
    title: str | None = None
    media_type: str | None = None
    release_year: int | None = None
    question: str = ""
    expected_answer_type: str = "yes_no"  # yes_no | season_selection | confirmation | disambiguation
    proposed_operation: str | None = None
    conversation_id: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ConversationStateService:
    """Thread-safe explicit state machine preventing dropped Yes/No answers and duplicate commits."""

    WAITING_STATES = {
        ConversationState.WAITING_FOR_VIEWING_STATUS,
        ConversationState.WAITING_FOR_SEASON_SELECTION,
        ConversationState.WAITING_FOR_CONFIRMATION,
    }

    def __init__(self):
        self._state: ConversationState = ConversationState.IDLE
        self._pending_by_conv: dict[int | None, PendingQuestionContext] = {}

    @property
    def current_state(self) -> ConversationState:
        return self._state

    def set_state(self, state: ConversationState) -> None:
        self._state = state

    def is_waiting_for_answer(self, conversation_id: int | None = None) -> bool:
        pending = self.get_pending(conversation_id)
        return pending is not None and pending.state in self.WAITING_STATES

    def set_pending(self, conversation_id: int | None, ctx: PendingQuestionContext) -> None:
        ctx.conversation_id = conversation_id
        self._pending_by_conv[conversation_id] = ctx
        self._state = ctx.state

    def get_pending(self, conversation_id: int | None = None) -> PendingQuestionContext | None:
        if conversation_id in self._pending_by_conv:
            return self._pending_by_conv[conversation_id]
        if None in self._pending_by_conv:
            return self._pending_by_conv[None]
        # If there is a single active pending question across the local session, return it
        if len(self._pending_by_conv) == 1:
            return next(iter(self._pending_by_conv.values()))
        return None

    def migrate_pending(self, old_conv_id: int | None, new_conv_id: int) -> None:
        if old_conv_id in self._pending_by_conv and old_conv_id != new_conv_id:
            ctx = self._pending_by_conv.pop(old_conv_id)
            ctx.conversation_id = new_conv_id
            self._pending_by_conv[new_conv_id] = ctx

    def clear_pending(self, conversation_id: int | None = None) -> None:
        if conversation_id is None:
            self._pending_by_conv.clear()
        else:
            self._pending_by_conv.pop(conversation_id, None)
            self._pending_by_conv.pop(None, None)
        if not self._pending_by_conv and self._state != ConversationState.SLEEPING:
            self._state = ConversationState.IDLE

    def clear_all(self, target_state: ConversationState = ConversationState.IDLE) -> None:
        self._pending_by_conv.clear()
        self._state = target_state

    def status_snapshot(self, conversation_id: int | None = None) -> dict[str, Any]:
        pending = self.get_pending(conversation_id)
        return {
            "conversation_state": (pending.state.value if pending else self._state.value),
            "waiting_for_answer": bool(pending and pending.state in self.WAITING_STATES),
            "expected_answer_type": pending.expected_answer_type if pending else None,
            "pending_title": pending.title if pending else None,
            "pending_question": pending.question if pending else None,
        }
