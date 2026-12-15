"""IT tools registry behind the "IT tools" tab: the Access Control Matrix kept live in the DB, plus the alerts
derived from it (license expiry, seat capacity, missing owner/admin) and the tool-name matcher used to tag
security advisories that mention one of our tools."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from advisory_pipeline import slack
from core.database import db_manager
from core.orm import ItTool, ToolAdmin
from dashboard import audit

logger = structlog.get_logger(__name__)

# (days left, step, level): the first row that applies wins. Slack fires again only when the step changes.
_EXPIRY_STEPS = (
    (-1, "expired", "critical"),
    (7, "7d", "critical"),
    (30, "30d", "warn"),
    (60, "60d", "warn"),
)
_CAPACITY_WARN = 0.9
_MIN_SEATS = 6  # a 1-unit "license" (firewall, time clock) is a device, not a seat pool


def compute_alerts(t: ItTool, today: date) -> list[dict[str, Any]]:
    """Alerts for one tool. `slack` marks the ones worth a message; the rest are only shown in the tab."""
    out: list[dict[str, Any]] = []
    if t.license_expiry:
        days = (t.license_expiry - today).days
        for limit, step, level in _EXPIRY_STEPS:
            if days <= limit:
                msg = (
                    f"License expired {-days} day{'s' if days != -1 else ''} ago"
                    if days < 0
                    else f"License expires in {days} day{'s' if days != 1 else ''} ({t.license_expiry:%d %b %Y})"
                )
                out.append(
                    {
                        "key": "expiry",
                        "step": step,
                        "level": level,
                        "message": msg,
                        "slack": True,
                    }
                )
                break
    if (
        t.licenses_total
        and t.licenses_total >= _MIN_SEATS
        and t.licenses_used is not None
    ):
        free = t.licenses_total - t.licenses_used
        if free <= 0:
            out.append(
                {
                    "key": "capacity",
                    "step": "full",
                    "level": "critical",
                    "slack": True,
                    "message": f"No free seats ({t.licenses_used}/{t.licenses_total} used)",
                }
            )
        elif t.licenses_used / t.licenses_total >= _CAPACITY_WARN:
            out.append(
                {
                    "key": "capacity",
                    "step": "90pct",
                    "level": "warn",
                    "slack": True,
                    "message": f"{free} seat{'s' if free != 1 else ''} left ({t.licenses_used}/{t.licenses_total} used)",
                }
            )
    if not (t.owner or "").strip():
        out.append(
            {
                "key": "owner",
                "step": "none",
                "level": "info",
                "message": "No owner recorded",
                "slack": False,
            }
        )
    if not t.admins:
        out.append(
            {
                "key": "admin",
                "step": "none",
                "level": "info",
                "message": "No administrator recorded",
                "slack": False,
            }
        )
    return out


def _tool(t: ItTool, today: date) -> dict[str, Any]:
    return {
        "id": t.id,
        "name": t.name,
        "department": t.department,
        "owner": t.owner,
        "description": t.description,
        "licensing": t.licensing,
        "default_access": t.default_access,
        "access_type": t.access_type,
        "approver": t.approver,
        "vendor": t.vendor,
        "plan": t.plan,
        "license_term": t.license_term,
        "users_list_url": t.users_list_url,
        "remarks": t.remarks,
        "license_expiry": t.license_expiry.isoformat() if t.license_expiry else None,
        "licenses_total": t.licenses_total,
        "licenses_used": t.licenses_used,
        "aliases": t.aliases,
        "watch_advisories": t.watch_advisories,
        "updated_by": t.updated_by,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        "admins": [
            {"id": a.id, "name": a.name, "email": a.email, "role": a.role}
            for a in t.admins
        ],
        "alerts": compute_alerts(t, today),
    }


async def list_tools(session: AsyncSession) -> dict[str, Any]:
    today = date.today()
    rows = (
        (
            await session.execute(
                select(ItTool)
                .options(selectinload(ItTool.admins))
                .order_by(ItTool.name, ItTool.department)
            )
        )
        .scalars()
        .all()
    )
    tools = [_tool(t, today) for t in rows]
    alerts = [a for t in tools for a in t["alerts"]]
    return {
        "tools": tools,
        "summary": {
            "total": len(tools),
            "critical": sum(a["level"] == "critical" for a in alerts),
            "expiring": sum(a["key"] == "expiry" for a in alerts),
            "capacity": sum(a["key"] == "capacity" for a in alerts),
            "unowned": sum(a["key"] == "owner" for a in alerts),
        },
    }


async def _get(session: AsyncSession, tool_id: int) -> ItTool | None:
    return (
        await session.execute(
            select(ItTool)
            .options(selectinload(ItTool.admins))
            .where(ItTool.id == tool_id)
        )
    ).scalar_one_or_none()


_FIELDS = (
    "name",
    "department",
    "owner",
    "description",
    "licensing",
    "default_access",
    "access_type",
    "approver",
    "vendor",
    "plan",
    "license_term",
    "users_list_url",
    "remarks",
    "license_expiry",
    "licenses_total",
    "licenses_used",
    "aliases",
    "watch_advisories",
)


def _snap(t: ItTool) -> dict[str, Any]:
    """Tool fields in a JSON-safe, comparable form (what the audit log stores)."""
    out = {k: getattr(t, k) for k in _FIELDS}
    out["license_expiry"] = t.license_expiry.isoformat() if t.license_expiry else None
    out["aliases"] = list(t.aliases or [])
    return out


def _who(a: dict[str, Any] | ToolAdmin) -> str:
    g = a.get if isinstance(a, dict) else lambda k: getattr(a, k)
    return " · ".join(str(x) for x in (g("name"), g("email"), g("role")) if x)


async def save_tool(
    session: AsyncSession,
    tool_id: int | None,
    fields: dict[str, Any],
    by: str,
    admins: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Create (tool_id None) or update, logging exactly what changed."""
    if tool_id is None:
        t = ItTool(**fields, updated_by=by, alerted={})
        t.admins = [ToolAdmin(**a) for a in admins or []]
        session.add(t)
        await session.flush()
        changes = {k: [None, v] for k, v in _snap(t).items() if v not in (None, [], "")}
        if admins:
            changes["administrators"] = [None, [_who(a) for a in admins]]
        audit.record(
            session,
            actor=by,
            scope=f"tool:{t.id}",
            entity="tool",
            name=t.name,
            action="create",
            changes=changes,
        )
    else:
        t = await _get(session, tool_id)
        if t is None:
            return None
        before = _snap(t)
        for k, v in fields.items():
            setattr(t, k, v)
        t.updated_by, t.updated_at = by, datetime.now(UTC)
        if changes := audit.diff(before, _snap(t)):
            audit.record(
                session,
                actor=by,
                scope=f"tool:{t.id}",
                entity="tool",
                name=t.name,
                action="update",
                changes=changes,
            )
    await session.commit()
    return _tool(await _get(session, t.id), date.today())


async def delete_tool(session: AsyncSession, tool_id: int, by: str) -> None:
    t = await _get(session, tool_id)
    if t is None:
        return
    audit.record(
        session,
        actor=by,
        scope=f"tool:{t.id}",
        entity="tool",
        name=t.name,
        action="delete",
        changes={
            "administrators": [[_who(a) for a in t.admins], None],
            "owner": [t.owner, None],
        },
    )
    await session.delete(t)
    await session.commit()


async def save_admin(
    session: AsyncSession,
    tool_id: int | None,
    admin_id: int | None,
    fields: dict[str, Any],
    by: str,
) -> dict[str, Any] | None:
    """Add (admin_id None, under tool_id) or edit an administrator; returns the refreshed tool."""
    if admin_id is None:
        if await session.get(ItTool, tool_id) is None:
            return None
        a = ToolAdmin(tool_id=tool_id, **fields)
        session.add(a)
        action, changes = "create", {k: [None, v] for k, v in fields.items() if v}
    else:
        a = await session.get(ToolAdmin, admin_id)
        if a is None:
            return None
        before = {k: getattr(a, k) for k in fields}
        for k, v in fields.items():
            setattr(a, k, v)
        action, changes = "update", audit.diff(before, fields)
    t = await session.get(ItTool, a.tool_id)
    t.updated_by, t.updated_at = by, datetime.now(UTC)
    if changes:
        audit.record(
            session,
            actor=by,
            scope=f"tool:{t.id}",
            entity="tool_admin",
            name=f"{a.name} on {t.name}",
            action=action,
            changes=changes,
        )
    await session.commit()
    return _tool(await _get(session, t.id), date.today())


async def delete_admin(
    session: AsyncSession, admin_id: int, by: str
) -> dict[str, Any] | None:
    a = await session.get(ToolAdmin, admin_id)
    if a is None:
        return None
    t = await session.get(ItTool, a.tool_id)
    audit.record(
        session,
        actor=by,
        scope=f"tool:{a.tool_id}",
        entity="tool_admin",
        name=f"{a.name} on {t.name}",
        action="delete",
        changes={"administrator": [_who(a), None]},
    )
    await session.delete(a)
    t.updated_by, t.updated_at = by, datetime.now(UTC)
    await session.commit()
    return _tool(await _get(session, t.id), date.today())


# ---- advisory matching -------------------------------------------------------------------------------------


def tool_terms(t: ItTool) -> list[str]:
    """What advisories call this tool. If aliases are listed they replace the display name: a bare name like
    "Zoom" also matches unrelated "reentrant zoom" bugs, so precise product names ("zoom workplace") win."""
    terms = [
        x.strip().lower() for x in (t.aliases or [t.name]) if x and len(x.strip()) >= 3
    ]
    return list(dict.fromkeys(terms))


def match_tools(text: str, tools: list[tuple[str, list[str]]]) -> list[str]:
    """Names of our tools mentioned in `text` (whole-word, case-insensitive). tools = [(name, terms)]."""
    low = (text or "").lower()
    return sorted(
        {
            n
            for n, terms in tools
            if any(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", low) for x in terms)
        }
    )


async def load_matchers(session: AsyncSession) -> list[tuple[str, list[str]]]:
    return [
        (t.name, tool_terms(t))
        for t in (
            await session.execute(select(ItTool).where(ItTool.watch_advisories))
        ).scalars()
    ]


# ---- Slack alerts job --------------------------------------------------------------------------------------


def format_tool_alert(t: ItTool, alerts: list[dict[str, Any]]) -> str:
    crit = any(a["level"] == "critical" for a in alerts)
    lines = [
        f"{':rotating_light:' if crit else ':warning:'} *{slack._esc(t.name)}*"
        + (f" ({slack._esc(t.department)})" if t.department else "")
    ]
    lines += [f"• {slack._esc(a['message'])}" for a in alerts]
    who = ", ".join(slack._esc(x) for x in [t.owner] if x) or "no owner recorded"
    return "\n".join(lines + [f"Owner: {who}"])


async def run_alerts() -> dict[str, int]:
    """Post each tool's new/changed license or capacity alerts once; clear the memory when the condition goes away."""
    today = date.today()
    sent = 0
    async with db_manager.session_factory()() as session:
        for t in (
            await session.execute(select(ItTool).options(selectinload(ItTool.admins)))
        ).scalars():
            current = {a["key"]: a for a in compute_alerts(t, today) if a["slack"]}
            fresh = [a for k, a in current.items() if t.alerted.get(k) != a["step"]]
            if fresh:
                if not await slack.post(format_tool_alert(t, fresh)):
                    continue  # leave `alerted` untouched so the next run retries
                sent += 1
                audit.record(
                    session,
                    actor="system",
                    scope=f"tool:{t.id}",
                    entity="tool",
                    name=t.name,
                    action="alert_sent",
                    note="; ".join(a["message"] for a in fresh),
                )
            if {k: a["step"] for k, a in current.items()} != t.alerted:
                t.alerted = {k: a["step"] for k, a in current.items()}
        await session.commit()
    return {"sent": sent}
