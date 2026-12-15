"""Read/write side of the Security advisories tab. Shows advisories flagged in the selected period plus
anything still open (so an unresolved P0 never scrolls out of view), and per-feed health."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from advisory_pipeline.sources import BY_ID
from core.orm import Advisory, AdvisorySource
from dashboard import audit
from dashboard.utils import resolve_period

_MAX_ROWS = 500
# Triage SLA from the registry's routing rules. P1's "1 business day" is approximated as 24h.
# Only P0 is a work queue with an SLA. P1 is informational: it never counts as open/overdue and drops out of the
# "still open" view after _P1_TTL, so nobody has to clear a daily pile.
SLA = {"P0": timedelta(hours=4)}
_P1_TTL = timedelta(days=7)
STATUSES = ("open", "acknowledged", "resolved")


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _row(a: Advisory, now: datetime) -> dict[str, Any]:
    due = a.first_flagged_at + SLA["P0"] if a.priority == "P0" else None
    return {
        "id": a.id,
        "title": a.title,
        "url": a.url,
        "priority": a.priority,
        "reason": a.reason,
        "method": a.method,
        "kev": a.kev,
        "cvss": a.cvss,
        "epss": a.epss,
        "epss_percentile": a.epss_percentile,
        "cve_ids": a.cve_ids,
        "affected_tools": a.affected_tools,
        "sources": a.sources,
        "published_at": _iso(a.published_at),
        "first_flagged_at": _iso(a.first_flagged_at),
        "slack_posted_at": _iso(a.slack_posted_at),
        "status": a.status,
        "note": a.note,
        "actioned_by": a.actioned_by,
        "actioned_at": _iso(a.actioned_at),
        "sla_due_at": _iso(due),
        "overdue": due is not None and a.status == "open" and now > due,
    }


async def get_advisories(session: AsyncSession, period: str) -> dict[str, Any]:
    start, end = resolve_period(period)
    now = datetime.now(UTC)
    rows = (
        (
            await session.execute(
                select(Advisory)
                .where(
                    or_(
                        Advisory.status == "open",
                        (Advisory.first_flagged_at >= start)
                        & (Advisory.first_flagged_at < end),
                    )
                )
                .order_by(Advisory.first_flagged_at.desc())
                .limit(_MAX_ROWS + 1)
            )
        )
        .scalars()
        .all()
    )
    truncated = len(rows) > _MAX_ROWS
    out = [_row(a, now) for a in rows[:_MAX_ROWS]]
    # P0 needing action first; then P1 by how likely it is to matter (KEV, EPSS, CVSS); closed items last.
    out.sort(
        key=lambda r: (
            r["status"] == "resolved",
            r["priority"] != "P0" or r["status"] != "open",
            -(r["epss"] or 0) if r["priority"] == "P1" else 0,
            -(r["cvss"] or 0) if r["priority"] == "P1" else 0,
            -datetime.fromisoformat(r["first_flagged_at"]).timestamp(),
        )
    )
    feeds = {f.id: f for f in (await session.execute(select(AdvisorySource))).scalars()}
    feed_rows = [
        {
            "id": s.id,
            "name": s.name,
            "tier": s.tier,
            "last_ok_at": _iso(feeds[s.id].last_ok_at) if s.id in feeds else None,
            "last_item_at": _iso(feeds[s.id].last_item_at) if s.id in feeds else None,
            "last_error": feeds[s.id].last_error if s.id in feeds else None,
        }
        for s in BY_ID.values()
    ]
    return {
        "summary": {
            "total": len(out),
            "p0": sum(r["priority"] == "P0" for r in out),
            "p1": sum(r["priority"] == "P1" for r in out),
            "open": sum(r["priority"] == "P0" and r["status"] == "open" for r in out),
            "p1_recent": sum(
                r["priority"] == "P1"
                and datetime.fromisoformat(r["first_flagged_at"])
                >= now - timedelta(hours=24)
                for r in out
            ),
            "overdue": sum(r["overdue"] for r in out),
            "kev": sum(r["kev"] for r in out),
        },
        "advisories": out,
        "feeds": feed_rows,
        "truncated": truncated,
    }


async def update_advisory(
    session: AsyncSession, advisory_id: str, status: str, note: str | None, by: str
) -> dict[str, Any] | None:
    a = await session.get(Advisory, advisory_id)
    if a is None:
        return None
    new_note = (note or "").strip()[:1000] or None
    changes = audit.diff(
        {"status": a.status, "note": a.note}, {"status": status, "note": new_note}
    )
    a.status, a.note = status, new_note
    a.actioned_by, a.actioned_at = by, datetime.now(UTC)
    if changes:
        audit.record(
            session,
            actor=by,
            scope=f"advisory:{a.id}",
            entity="advisory",
            name=a.title[:200],
            action={
                "acknowledged": "acknowledge",
                "resolved": "resolve",
                "open": "reopen",
            }[status],
            changes=changes,
            note=new_note,
        )
    await session.commit()
    return _row(a, datetime.now(UTC))
