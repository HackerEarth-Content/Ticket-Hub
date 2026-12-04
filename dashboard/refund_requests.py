"""Read side of the Refund requests tab: rows (with their event log) whose ticket entered
Pending on Finance inside the selected period."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.orm import RefundRequest, RefundRequestEvent
from dashboard.utils import resolve_period

_MAX_ROWS = 500


async def get_refund_requests(session: AsyncSession, period: str) -> dict[str, Any]:
    start, end = resolve_period(period)
    rows = (
        (
            await session.execute(
                select(RefundRequest)
                .where(
                    RefundRequest.entered_finance_at >= start,
                    RefundRequest.entered_finance_at < end,
                )
                .order_by(RefundRequest.entered_finance_at.desc())
                .limit(_MAX_ROWS)
            )
        )
        .scalars()
        .all()
    )
    events: dict[str, list[dict[str, Any]]] = {r.ticket_id: [] for r in rows}
    if rows:
        for e in (
            await session.execute(
                select(RefundRequestEvent)
                .where(RefundRequestEvent.ticket_id.in_(events))
                .order_by(RefundRequestEvent.at, RefundRequestEvent.id)
            )
        ).scalars():
            events[e.ticket_id].append(
                {"at": e.at.isoformat(), "event": e.event, "detail": e.detail}
            )

    def iso(d):
        return d.isoformat() if d else None

    out = [
        {
            "ticket_id": r.ticket_id,
            "subject": r.subject,
            "admin_email": r.admin_email,
            "account_name": r.account_name,
            "entered_finance_at": iso(r.entered_finance_at),
            "first_seen_at": iso(r.first_seen_at),
            "processed_at": iso(r.processed_at),
            "outcome": r.outcome,
            "failed_step": r.failed_step,
            "reason": r.reason,
            "dry_run": r.dry_run,
            "billing": r.billing,
            "steps": r.steps or [],
            "attempts": r.attempts,
            "last_error": r.last_error,
            "events": events[r.ticket_id],
        }
        for r in rows
    ]
    count = lambda o: sum(1 for r in rows if r.outcome == o)  # noqa: E731
    return {
        "summary": {
            "total": len(rows),
            "approved": count("approved"),
            "rejected": count("rejected"),
            "retrying": count("error_retrying"),
            "skipped": count("skipped"),
        },
        "requests": out,
        "truncated": len(rows) == _MAX_ROWS,
    }
