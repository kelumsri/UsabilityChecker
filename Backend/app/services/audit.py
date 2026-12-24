"""Operational audit logging (FR-028). Never stores respondent identity."""

from __future__ import annotations

import sqlite3
from typing import Any


def log_audit_event(
    conn: sqlite3.Connection,
    researcher_id: int | None,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    details: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (researcher_id, action, entity_type, entity_id, details)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            researcher_id,
            action,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            details,
        ),
    )
