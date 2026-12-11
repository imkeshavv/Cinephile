"""MetadataReconciler: Cross-checks multi-source facts, tracks conflicts, protects manual overrides."""
from __future__ import annotations

import json
from typing import Any

from app.db.database import DatabaseManager, json_loads_safe


class MetadataReconciler:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def reconcile(
        self,
        primary: dict[str, Any] | None,
        secondary: dict[str, Any] | None = None,
        manual_overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Merge provider payloads, identify conflicts and missing fields, never override manual locks."""
        manual_overrides = manual_overrides or {}
        merged: dict[str, Any] = {}
        conflicts: list[dict[str, Any]] = []
        missing_fields: list[str] = []

        if primary:
            merged.update({k: v for k, v in primary.items() if v is not None})

        if secondary:
            for field in ("official_runtime_minutes", "release_year", "external_rating"):
                p_val = merged.get(field)
                s_val = secondary.get(field)
                if p_val is not None and s_val is not None and p_val != s_val:
                    conflicts.append(
                        {
                            "field": field,
                            "primary_value": p_val,
                            "secondary_value": s_val,
                            "resolution": "kept_primary_tmdb",
                        }
                    )
                elif p_val is None and s_val is not None:
                    merged[field] = s_val
            if secondary.get("awards"):
                merged["awards"] = list(dict.fromkeys((merged.get("awards") or []) + secondary["awards"]))
            if secondary.get("external_ids"):
                merged.setdefault("external_ids", {}).update(secondary["external_ids"])

        # Protect manual overrides from being overwritten by external sources
        protected_fields: list[str] = []
        for field, manual_val in manual_overrides.items():
            merged[field] = manual_val
            protected_fields.append(field)

        for req_field in ("release_year", "official_runtime_minutes", "overview", "poster_url", "genres"):
            val = merged.get(req_field)
            if val is None or val == [] or val == "":
                missing_fields.append(req_field)

        confidence = 0.95 if primary else (0.75 if secondary else 0.6)
        if conflicts:
            confidence = round(max(0.5, confidence - 0.05 * len(conflicts)), 2)

        return {
            "merged": merged,
            "conflicts": conflicts,
            "missing_fields": missing_fields,
            "protected_manual_fields": protected_fields,
            "confidence": confidence,
        }

    def record_provenance(
        self,
        conn: Any,
        title_id: int,
        provider: str,
        payload: dict[str, Any],
        confidence: float,
        conflicts: list[dict[str, Any]],
    ) -> None:
        self.db.execute(
            conn,
            "INSERT INTO metadata_sources (title_id, provider, payload_json, confidence, conflicts_json) "
            "VALUES (?, ?, ?, ?, ?)",
            (title_id, provider, json.dumps(payload), confidence, json.dumps(conflicts)),
        )

    def record_field_change(
        self,
        conn: Any,
        title_id: int,
        field_name: str,
        old_value: Any,
        new_value: Any,
        source: str,
        is_manual_override: bool = False,
    ) -> None:
        self.db.execute(
            conn,
            "INSERT INTO metadata_changes (title_id, field_name, old_value, new_value, source, is_manual_override) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                title_id,
                field_name,
                json.dumps(old_value) if old_value is not None else None,
                json.dumps(new_value) if new_value is not None else None,
                source,
                1 if is_manual_override else 0,
            ),
        )
        if is_manual_override:
            row = self.db.fetchone(conn, "SELECT manual_overrides_json FROM titles WHERE id = ?", (title_id,))
            overrides = json_loads_safe(row["manual_overrides_json"] if row else "{}", {})
            overrides[field_name] = new_value
            self.db.execute(
                conn,
                "UPDATE titles SET manual_overrides_json = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps(overrides), title_id),
            )
