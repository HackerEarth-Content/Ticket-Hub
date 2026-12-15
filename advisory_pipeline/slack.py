"""Slack posting via an incoming webhook (works for private channels as long as the person who created the
webhook was a member). Off unless ADVISORY_SLACK_ENABLED and a webhook URL are set.

Send a test message:  python -m advisory_pipeline.slack"""

from __future__ import annotations

import asyncio
from urllib.parse import quote

import httpx
import structlog

from core.config import settings

logger = structlog.get_logger(__name__)
_ATTEMPTS = 3


def enabled() -> bool:
    return bool(settings.ADVISORY_SLACK_ENABLED and settings.ADVISORY_SLACK_WEBHOOK_URL)


def _esc(text: str | None) -> str:
    """Feed text is untrusted: Slack treats <...> as links/mentions (<!channel>, <@U..>), so neutralise it."""
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _esc_url(url: str) -> str:
    """Belt and braces on top of parsers.safe_url (older stored rows predate it): nothing in a URL may close the
    <url|text> link or start a new Slack token."""
    return quote(url, safe=":/?#[]@!$&'()*+,;=%~-._").replace("&", "&amp;")


def format_advisory(a, escalated: bool = False) -> str:
    badges = ["*P0*" if a.priority == "P0" else f"*{a.priority}*"]
    if a.kev:
        badges.append("*KEV: exploited in the wild*")
    if a.cvss is not None:
        badges.append(f"CVSS {a.cvss}")
    if a.epss is not None:
        badges.append(f"EPSS {a.epss:.2f}")
    if escalated:
        badges.append("escalated")
    title = _esc(a.title).replace("|", "¦")
    title = f"<{_esc_url(a.url)}|{title}>" if a.url else title
    icon = ":rotating_light:" if a.priority == "P0" else ":information_source:"
    lines = [f"{icon} {' · '.join(badges)}", title]
    if a.affected_tools:
        lines.append(
            f":dart: Affects our tools: {', '.join(_esc(t) for t in a.affected_tools)}"
        )
    if a.reason:
        lines.append(f"_{_esc(a.reason)}_")
    srcs = ", ".join(_esc(s["name"]) for s in a.sources)
    foot = f"Via {srcs}"
    if a.priority == "P0":
        foot += " · triage within 4h"
    if settings.FRONTEND_URL:
        foot += f" · <{settings.FRONTEND_URL.rstrip('/')}|Open in TicketHub>"
    lines.append(foot)
    mentions = []
    if a.priority == "P0":
        mentions.append(settings.ADVISORY_SLACK_MENTIONS)
        if a.kev:
            mentions.append(settings.ADVISORY_SLACK_KEV_MENTIONS)
    if cc := " ".join(m for m in mentions if m):
        lines.append(f"cc {cc}")
    return "\n".join(lines)


def format_feed_alert(name: str, why: str, error: str | None) -> str:
    detail = f"\n`{_esc(error)}`" if error else ""
    return f":warning: Advisory feed *{_esc(name)}* has been {why} for 14+ days; new advisories from it may be missed.{detail}"


async def post(text: str) -> bool:
    if not enabled():
        return False
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post(
                    settings.ADVISORY_SLACK_WEBHOOK_URL, json={"text": text}
                )
                r.raise_for_status()
            return True
        except Exception:
            logger.warning("advisory_slack_post_failed", attempt=attempt, of=_ATTEMPTS)
            if attempt < _ATTEMPTS:
                await asyncio.sleep(2**attempt)
    return False


if __name__ == "__main__":
    ok = asyncio.run(
        post(
            ":white_check_mark: TicketHub advisory alerts are connected (test message)."
        )
    )
    print(
        "sent"
        if ok
        else "NOT sent: set ADVISORY_SLACK_ENABLED=true and ADVISORY_SLACK_WEBHOOK_URL"
    )
