"""Audit trail. `record` adds the log row to the caller's session, so it commits (or rolls back) together with the
change itself; it also emits a structured log line for anyone tailing the service logs."""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.orm import AuditLog

logger = structlog.get_logger("audit")
_MAX_NOTE = 1000


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[Any]]:
    """{field: [old, new]} for the fields that actually changed."""
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}


def record(
    session: AsyncSession,
    *,
    actor: str,
    scope: str,
    entity: str,
    name: str,
    action: str,
    changes: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    session.add(
        AuditLog(
            actor=actor,
            scope=scope,
            entity=entity,
            entity_name=name,
            action=action,
            changes=changes or {},
            note=(note or None) and note[:_MAX_NOTE],
        )
    )
    logger.info(
        "audit",
        actor=actor,
        scope=scope,
        entity=entity,
        name=name,
        action=action,
        fields=list(changes or {}),
    )


async def list_events(
    session: AsyncSession, kind: str, scope: str | None, limit: int
) -> list[dict[str, Any]]:
    q = select(AuditLog).order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit)
    # `kind` is the access boundary (the route's guard is chosen by it), so it always applies; scope only narrows.
    q = q.where(AuditLog.scope.startswith(f"{kind}:"))
    if scope:
        q = q.where(AuditLog.scope == scope)
    return [
        {
            "id": e.id,
            "at": e.at.isoformat(),
            "actor": e.actor,
            "scope": e.scope,
            "entity": e.entity,
            "name": e.entity_name,
            "action": e.action,
            "changes": e.changes,
            "note": e.note,
        }
        for e in (await session.execute(q)).scalars()
    ]
