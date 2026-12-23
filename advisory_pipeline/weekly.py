"""Monday 09:00 IST Slack summary of the advisories flagged the previous Monday to Sunday. The scheduler calls
this often; an audit_log row marks the week as sent, so a restart neither skips nor repeats it."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from advisory_pipeline import slack
from core.config import settings
from core.database import db_manager
from core.orm import Advisory, AuditLog
from dashboard import audit

IST = ZoneInfo("Asia/Kolkata")
_FIRST = date(2026, 12, 28)  # so deploying mid-week doesn't send one straight away
_LIST_MAX = 15


def due_week(now: datetime) -> date | None:
    """The Monday whose summary is due at `now`, if any."""
    local = now.astimezone(IST)
    monday = local.date() - timedelta(days=local.weekday())
    if monday < _FIRST or local < datetime.combine(monday, time(9), IST):
        return None
    return monday


def _line(a) -> str:
    title = slack._esc(a.title).replace("|", "¦")[:150]
    if a.url:
        title = f"<{slack._esc_url(a.url)}|{title}>"
    why = f" _{slack._esc(a.reason)}_" if a.reason else ""
    return f"• {title} ({a.status}){why}"


def _section(heading: str, rows: list) -> list[str]:
    if not rows:
        return []
    more = [f"…and {len(rows) - _LIST_MAX} more"] if len(rows) > _LIST_MAX else []
    return ["", f"*{heading}*", *map(_line, rows[:_LIST_MAX]), *more]


def format_summary(monday: date, week: list, older_open: list) -> str:
    p0 = [a for a in week if a.priority == "P0"]
    p1 = [a for a in week if a.priority == "P1"]
    start, end = monday - timedelta(days=7), monday - timedelta(days=1)
    lines = [
        f":bar_chart: *Security advisories, {start:%d %b} to {end:%d %b}*",
        f"{len(p0)} P0 · {len(p1)} P1"
        if week
        else "No advisories were flagged this week.",
        *_section("P0", p0),
        *_section("P1", p1),
        *_section("Older P0s still open", older_open),
    ]
    if settings.FRONTEND_URL:
        lines += ["", f"<{settings.FRONTEND_URL.rstrip('/')}|Open in TicketHub>"]
    return "\n".join(lines)


async def run_once(now: datetime | None = None) -> bool:
    monday = due_week(now or datetime.now(IST))
    if monday is None:
        return False
    end = datetime.combine(monday, time(), IST)
    start = end - timedelta(days=7)
    scope = f"weekly:{monday.isoformat()}"
    async with db_manager.session_factory()() as session:
        if await session.scalar(
            select(AuditLog.id).where(AuditLog.scope == scope).limit(1)
        ):
            return False
        rows = (
            await session.scalars(
                select(Advisory)
                .where(
                    Advisory.first_flagged_at < end,
                    or_(
                        Advisory.first_flagged_at >= start,
                        (Advisory.priority == "P0") & (Advisory.status == "open"),
                    ),
                )
                .order_by(Advisory.first_flagged_at.desc())
            )
        ).all()
        week = [a for a in rows if a.first_flagged_at >= start]
        older = [a for a in rows if a.first_flagged_at < start]
        if not await slack.post(format_summary(monday, week, older)):
            return False  # not marked, so the next tick retries
        audit.record(
            session,
            actor="system",
            scope=scope,
            entity="advisory",
            name=f"Weekly summary {monday.isoformat()}",
            action="alert_sent",
        )
        await session.commit()
    return True
