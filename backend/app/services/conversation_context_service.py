"""ConversationContextService: Active conversation IDs, temporary memory, and safe session reset."""
from __future__ import annotations

import json
from typing import Any

from app.db.database import DatabaseManager


class ConversationContextService:
    """Manages active conversation context without ever touching permanent entertainment records."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self._temp_context: dict[int | None, dict[str, Any]] = {}
        self.active_conversation_id: int | None = None

    def set_context_value(self, conversation_id: int | None, key: str, value: Any) -> None:
        bucket = self._temp_context.setdefault(conversation_id, {})
        bucket[key] = value

    def get_context(self, conversation_id: int | None) -> dict[str, Any]:
        return self._temp_context.get(conversation_id) or self._temp_context.get(None) or {}

    def clear_context(self, conversation_id: int | None = None) -> None:
        if conversation_id is None:
            self._temp_context.clear()
        else:
            self._temp_context.pop(conversation_id, None)
            self._temp_context.pop(None, None)

    def create_fresh_conversation(self, user_id: int | None = None, title: str = "Fresh ORBIT Session") -> int:
        """Create a brand new conversation ID in agent_conversations without altering library/history."""
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            cur = self.db.execute(
                conn,
                "INSERT INTO agent_conversations (user_id, title, messages_json) VALUES (?, ?, ?)",
                (uid, title, json.dumps([])),
            )
            new_id = int(cur.lastrowid)
        self.clear_context(None)
        self.active_conversation_id = new_id
        return new_id
