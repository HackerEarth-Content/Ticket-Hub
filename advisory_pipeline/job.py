"""Advisory polling job. Every tick it polls the feeds that are due, keeps only items newer than the
feed's last successful poll, scores them (rules -> EPSS -> AI for unscored), and stores/posts only the
P0/P1 ones. Nothing about a poll itself is stored except the per-feed health row."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import structlog

from advisory_pipeline import llm, slack
from advisory_pipeline.engine import (
    Decision,
    classify,
    more_urgent,
    primary_id,
)
from advisory_pipeline.parsers import Item, parse_feed, parse_ghsa, parse_kev, parse_nvd
from advisory_pipeline.sources import SOURCES, Source
from advisory_pipeline.stack import STACK
from core.config import settings
from core.database import db_manager
from core.orm import Advisory, AdvisorySource
from dashboard.it_tools import load_matchers, match_tools

logger = structlog.get_logger(__name__)

_FIRST_RUN_LOOKBACK = timedelta(
    days=3
)  # don't flood Slack with a feed's whole history on first poll
_OVERLAP = timedelta(hours=1)
_SILENT_AFTER = timedelta(days=14)
_SLACK_MAX_AGE = timedelta(days=7)  # older items surfacing late are dashboard-only
_SLACK_PER_RUN = 10  # hard stop on a flood (first run, new alias, bad feed): the rest stay on the dashboard
slack_budget = {"left": _SLACK_PER_RUN}


def reset_slack_budget() -> None:
    slack_budget["left"] = _SLACK_PER_RUN


_MAX_NEW_PER_SOURCE = 40
_UA = {"User-Agent": "TicketHub-AdvisoryPoller/1.0"}
_last_polled: dict[
    str, datetime
] = {}  # in-memory only: restart just polls everything once


async def _fetch(http: httpx.AsyncClient, src: Source, since: datetime) -> list[Item]:
    headers, params = dict(_UA), {}
    if src.kind == "ghsa" and settings.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {settings.GITHUB_TOKEN}"
    if src.kind == "nvd":
        fmt = "%Y-%m-%dT%H:%M:%S.000"
        now = datetime.now(UTC)
        params = {"pubStartDate": since.strftime(fmt), "pubEndDate": now.strftime(fmt)}
        if settings.NVD_API_KEY:
            headers["apiKey"] = settings.NVD_API_KEY
    # httpx replaces the URL's own query string when params is passed, even if empty
    r = await http.get(
        src.url, headers=headers, **({"params": params} if params else {})
    )
    r.raise_for_status()
    if src.kind == "kev":
        return parse_kev(r.text)
    if src.kind == "nvd":
        return parse_nvd(r.text)
    if src.kind == "ghsa":
        return parse_ghsa(src.id, r.text)
    return parse_feed(src.id, r.text)


async def fetch_epss(
    http: httpx.AsyncClient, cves: list[str]
) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for i in range(0, len(cves), 100):
        try:
            r = await http.get(
                "https://api.first.org/data/v1/epss",
                params={"cve": ",".join(cves[i : i + 100])},
            )
            r.raise_for_status()
            for d in r.json().get("data", []):
                out[d["cve"]] = (float(d["epss"]), float(d["percentile"]))
        except Exception:
            logger.exception(
                "advisory_epss_failed"
            )  # EPSS only ever upgrades; missing is safe
    return out


def _dropped(src: Source, it: Item) -> None:
    """Audit trail for the relevance gate: what was left out, so gaps in stack.py can be found."""
    logger.info("advisory_dropped", source=src.id, title=it.title, url=it.url)


async def _score(
    http: httpx.AsyncClient, src: Source, items: list[Item], assets=()
) -> tuple[list[tuple[Item, Decision, tuple | None]], bool]:
    """(flagged, ai_failed). ai_failed means some unscored items got no AI answer, so the caller must not
    advance the feed's clock past them."""
    epss = await fetch_epss(http, sorted({c for it in items for c in it.cve_ids}))
    flagged, unscored = [], []
    for it in items:
        e = max((epss[c] for c in it.cve_ids if c in epss), default=None)
        d = classify(it, e[0] if e else None, require_epss=src.require_epss)
        hit = match_tools(f"{it.title} {it.summary}", [*assets, *STACK])
        if isinstance(d, Decision) and hit:
            d = Decision(d.priority, f"{', '.join(hit)}: {d.reason}", d.method)
            flagged.append((it, d, e))
        elif d is not None and src.ai:  # unscored, or scored but naming nothing of ours
            unscored.append((it, e))
        elif d is not None:
            _dropped(src, it)
    # Without a dependency list we can't tell if a GHSA/NVD item affects us, so those feeds never page Slack on their own.
    if src.max_priority == "P1":
        flagged = [
            (it, Decision("P1", d.reason, d.method) if d.priority == "P0" else d, e)
            for it, d, e in flagged
        ]
    ai, unanswered = await llm.classify_items(
        [it for it, _ in unscored], [name for name, _ in assets]
    )
    for i, (it, e) in enumerate(unscored):
        d = ai.get(i)
        if (
            d is None
            and i in unanswered
            and src.tier == "P0"
            and match_tools(f"{it.title} {it.summary}", [*assets, *STACK])
        ):
            d = Decision(
                src.tier, f"{src.name} (no AI classification available)", "source_tier"
            )
        if d:
            flagged.append((it, d, e))
        elif i not in unanswered:
            _dropped(src, it)
    return flagged, bool(unanswered)


async def _store(
    session, it: Item, d: Decision, epss: tuple | None, src: Source, assets=()
) -> None:
    aid = primary_id(it)
    link = {"source": src.id, "name": src.name, "url": it.url}
    row = await session.get(Advisory, aid)
    escalated = False
    hit = match_tools(f"{it.title} {it.summary}", list(assets))
    if row is None:
        row = Advisory(
            id=aid,
            title=it.title,
            url=it.url,
            priority=d.priority,
            reason=d.reason,
            method=d.method,
            kev=it.kev,
            cvss=it.cvss,
            epss=epss[0] if epss else None,
            epss_percentile=epss[1] if epss else None,
            cve_ids=it.cve_ids,
            sources=[link],
            affected_tools=hit,
            published_at=it.published,
            status="open",
        )
        session.add(row)
    else:
        if all(s["source"] != src.id for s in row.sources):
            row.sources = [*row.sources, link]
        row.kev = row.kev or it.kev
        row.affected_tools = sorted({*row.affected_tools, *hit})
        row.cvss = row.cvss if row.cvss is not None else it.cvss
        if epss and row.epss is None:
            row.epss, row.epss_percentile = epss
        if more_urgent(d.priority, row.priority):
            row.priority, row.reason, row.method, row.status = (
                d.priority,
                d.reason,
                d.method,
                "open",
            )
            row.slack_posted_at = None  # re-announce at the higher priority
            escalated = True
        elif row.slack_posted_at is not None:
            return
    # P1 is dashboard-only unless it names one of our tools (registry: P1 posts only on an asset match); P0 always posts.
    fresh = (
        it.published is None or (datetime.now(UTC) - it.published < _SLACK_MAX_AGE)
    )  # an old item surfacing late (a new tool or alias, a first run) is dashboard-only, never a Slack backlog
    if (
        fresh
        and (row.priority == "P0" or row.affected_tools)
        and row.slack_posted_at is None
        and slack_budget["left"] > 0
        and await slack.post(slack.format_advisory(row, escalated))
    ):
        slack_budget["left"] -= 1
        row.slack_posted_at = datetime.now(UTC)


async def _health_alert(session, row: AdvisorySource, now: datetime) -> None:
    """Silent feed = missed advisories. Alert when it has errored, or posted nothing, for 14 days."""
    last_ok = row.last_ok_at or row.first_seen_at
    last_item = row.last_item_at or row.first_seen_at
    if (now - last_ok < _SILENT_AFTER and now - last_item < _SILENT_AFTER) or (
        row.health_alerted_at and now - row.health_alerted_at < _SILENT_AFTER
    ):
        return
    why = "erroring" if row.last_error else "silent"
    if await slack.post(slack.format_feed_alert(row.name, why, row.last_error)):
        row.health_alerted_at = now


async def run_once() -> dict[str, int]:
    now = datetime.now(UTC)
    reset_slack_budget()
    stats = {"polled": 0, "items": 0, "flagged": 0, "errors": 0}
    async with (
        httpx.AsyncClient(timeout=30, follow_redirects=True) as http,
        db_manager.session_factory()() as session,
    ):
        assets = await load_matchers(session)
        for src in SOURCES:
            if (last := _last_polled.get(src.id)) and now - last < timedelta(
                minutes=src.every_min
            ) - timedelta(seconds=30):
                continue
            _last_polled[src.id] = now
            row = await session.get(AdvisorySource, src.id)
            if row is None:
                row = AdvisorySource(
                    id=src.id, name=src.name, tier=src.tier, first_seen_at=now
                )
                session.add(row)
            since = (
                (row.last_ok_at - _OVERLAP)
                if row.last_ok_at
                else now - _FIRST_RUN_LOOKBACK
            )
            try:
                items = await _fetch(http, src, since)
                new = [i for i in items if i.published and i.published >= since]
                new.sort(key=lambda i: i.published, reverse=True)
                if src.ai:  # the cap protects LLM spend; non-AI feeds (NVD) are scored by rules only
                    new = new[:_MAX_NEW_PER_SOURCE]
                flagged, ai_failed = await _score(http, src, new, assets)
                for it, d, e in flagged:
                    await _store(session, it, d, e, src, assets)
                if ai_failed:
                    # Keep last_ok_at where it was: the window re-covers these items next poll (stored items are
                    # idempotent and never re-post), instead of silently losing the ones the AI couldn't judge.
                    row.last_error = (
                        "AI classification unavailable; will retry next poll"
                    )
                else:
                    row.last_ok_at, row.last_error = now, None
                    if new:
                        row.last_item_at = now
                stats["items"] += len(new)
                stats["flagged"] += len(flagged)
            except Exception as exc:
                await session.rollback()
                # rollback expired the row; re-fetch to record the failure
                row = await session.get(AdvisorySource, src.id) or AdvisorySource(
                    id=src.id, name=src.name, tier=src.tier, first_seen_at=now
                )
                row.last_error = f"{type(exc).__name__}: {exc}"[:300]
                session.add(row)
                stats["errors"] += 1
                logger.warning(
                    "advisory_source_failed", source=src.id, error=row.last_error
                )
            stats["polled"] += 1
            await _health_alert(session, row, now)
            await session.commit()
    return stats
