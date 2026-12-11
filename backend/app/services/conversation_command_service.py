"""ConversationCommandService: Exit, Abort, Forget Conversation, Start Fresh, Sleep & Wake."""
from __future__ import annotations

from typing import Any

from app.services.conversation_context_service import ConversationContextService
from app.services.conversation_state_service import ConversationState, ConversationStateService


class ConversationCommandService:
    """Executes conversation lifecycle commands safely without ever deleting permanent user data."""

    def __init__(self, state_svc: ConversationStateService, context_svc: ConversationContextService):
        self.state = state_svc
        self.context = context_svc

    def execute_command(self, cmd: str, conversation_id: int | None = None, user_id: int | None = None) -> dict[str, Any]:
        if cmd == "exit":
            self.state.clear_all(target_state=ConversationState.IDLE)
            self.context.clear_context(None)
            self.context.active_conversation_id = None
            return {
                "reply": "Voice assistant stopped. Goodbye, Boss.",
                "action_taken": "voice_exit",
                "conversation_id": None,
                "data": {
                    "state": "INACTIVE",
                    "exit_assistant": True,
                    "stop_listening": True,
                    "stop_tts": True,
                    "close_ws": True,
                    "reset_conversation": True,
                    "return_to": "/",
                },
            }

        if cmd == "stop_listening":
            return {
                "reply": "Microphone paused, Boss.",
                "action_taken": "stop_listening",
                "conversation_id": conversation_id,
                "data": {"stop_listening": True},
            }

        if cmd == "abort":
            self.state.clear_pending(conversation_id)
            self.state.set_state(ConversationState.IDLE)
            return {
                "reply": "Task aborted, Boss.",
                "action_taken": "conversation_abort",
                "conversation_id": conversation_id,
                "data": {"state": ConversationState.IDLE.value},
            }

        if cmd == "forget_conversation":
            self.state.set_state(ConversationState.RESETTING)
            self.state.clear_all(target_state=ConversationState.IDLE)
            self.context.clear_context(None)
            new_id = self.context.create_fresh_conversation(user_id=user_id, title="Fresh ORBIT Session")
            return {
                "reply": "Conversation context cleared, Boss. Starting fresh.",
                "action_taken": "forget_conversation",
                "conversation_id": new_id,
                "data": {"new_conversation_id": new_id, "state": ConversationState.IDLE.value},
            }

        if cmd == "start_fresh":
            self.state.set_state(ConversationState.RESETTING)
            self.state.clear_all(target_state=ConversationState.IDLE)
            self.context.clear_context(None)
            new_id = self.context.create_fresh_conversation(user_id=user_id, title="New ORBIT Conversation")
            return {
                "reply": "Started a fresh conversation, Boss. All your saved movies and history are safe.",
                "action_taken": "start_fresh",
                "conversation_id": new_id,
                "data": {"new_conversation_id": new_id, "state": ConversationState.IDLE.value},
            }

        return {"reply": "Ready, Boss.", "action_taken": "noop", "conversation_id": conversation_id, "data": {}}
