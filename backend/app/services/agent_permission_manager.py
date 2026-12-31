"""AgentPermissionManager: Project-scoped permissions, confirmation tokens, and audit logging."""
from __future__ import annotations

import json
import secrets
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe

SENSITIVE_ACTIONS = {
    "delete_title",
    "replace_history",
    "destructive_database_reset",
    "merge_records",
    "overwrite_manual_correction",
}


class AgentPermissionManager:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def requires_confirmation(self, action_name: str) -> bool:
        return action_name in SENSITIVE_ACTIONS

    def log_action(
        self,
        action_name: str,
        parameters: dict[str, Any],
        affected_records: list[Any] | None = None,
        sources: list[str] | None = None,
        status: str = "completed",
        result_summary: str | None = None,
        conversation_id: int | None = None,
        requires_confirmation: bool = False,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        token = secrets.token_hex(12) if requires_confirmation and status == "pending_confirmation" else None
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            action_id = self.db.insert_returning_id(
                conn,
                """
                INSERT INTO agent_actions (
                    user_id, conversation_id, action_name, parameters_json, affected_records_json,
                    sources_json, requires_confirmation, confirmation_token, status, result_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    conversation_id,
                    action_name,
                    json.dumps(parameters),
                    json.dumps(affected_records or []),
                    json.dumps(sources or []),
                    1 if requires_confirmation else 0,
                    token,
                    status,
                    result_summary,
                ),
            )
            row = self.db.fetchone(conn, "SELECT * FROM agent_actions WHERE id = ?", (action_id,))
        return row or {}

    def get_pending_action(self, confirmation_token: str) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = self.db.fetchone(
                conn,
                "SELECT * FROM agent_actions WHERE confirmation_token = ? AND status = 'pending_confirmation'",
                (confirmation_token,),
            )
        if not row:
            return None
        row["parameters"] = json_loads_safe(row.get("parameters_json"), {})
        return row

    def resolve_pending_action(self, confirmation_token: str, status: str, result_summary: str) -> dict[str, Any]:
        with self.db.transaction() as conn:
            self.db.execute(
                conn,
                "UPDATE agent_actions SET status = ?, result_summary = ? WHERE confirmation_token = ?",
                (status, result_summary, confirmation_token),
            )
            row = self.db.fetchone(
                conn, "SELECT * FROM agent_actions WHERE confirmation_token = ?", (confirmation_token,)
            )
        return row or {}

    def list_actions(self, limit: int = 50, user_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            uid = user_id or self.db.get_default_user_id(conn)
            rows = self.db.fetchall(
                conn,
                "SELECT * FROM agent_actions WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (uid, limit),
            )
        for r in rows:
            r["parameters"] = json_loads_safe(r.get("parameters_json"), {})
            r["affected_records"] = json_loads_safe(r.get("affected_records_json"), [])
            r["sources"] = json_loads_safe(r.get("sources_json"), [])
            r["requires_confirmation"] = bool(r.get("requires_confirmation"))
        return rows
