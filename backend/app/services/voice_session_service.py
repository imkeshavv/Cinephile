"""VoiceSessionService: Synchronizes hardware/browser mic state with ConversationStateService."""
from __future__ import annotations

from typing import Any

from app.services.conversation_state_service import ConversationStateService
from app.services.voice_assistant import VoiceAssistant


class VoiceSessionService:
    """Single source of truth for ORBIT voice + conversation waiting status."""

    def __init__(self, voice: VoiceAssistant, conv_state: ConversationStateService):
        self.voice = voice
        self.conv_state = conv_state

    def get_full_status(self, conversation_id: int | None = None) -> dict[str, Any]:
        st = self.voice.status()
        snap = self.conv_state.status_snapshot(conversation_id)
        return {**st, **snap}
