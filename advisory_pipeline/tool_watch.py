"""Tool-driven vulnerability watch. The general feeds only surface what is already widely exploited; this asks NVD
directly "what was published about the tools we use?" -- one exact-phrase search per product name on the IT tools
list -- so a new High/Critical flaw in our own software is flagged even while its exploit score is still near zero.

Runs on a schedule (core.scheduler). Items go through the same store as every other feed, so duplicates merge by CVE
and nothing is announced twice."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import structlog

from advisory_pipeline import job
from advisory_pipeline.engine import Decision, classify
from advisory_pipeline.parsers import Item, parse_nvd
from advisory_pipeline.sources import Source
from core.config import settings
from core.database import db_manager
from dashboard.it_tools import load_matchers, match_tools

logger = structlog.get_logger(__name__)

_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
_WINDOW = timedelta(
    days=7
)  # re-read each run: a CVE often gets its CVSS score days after it is published
SOURCE = Source(
    "toolwatch",
    "NVD: tools we use",
    "P1",
    "nvd",
    _URL,
    180,
    ai=False,
    max_priority="P0",
)


def search_terms(assets: list[tuple[str, list[str]]]) -> list[str]:
    """One NVD search per distinct product name."""
    return sorted({t for _, terms in assets for t in terms})


def decide(item: Item, epss: tuple[float, float] | None = None) -> Decision | None:
    """Same bar as the other firehose feeds so a Patch Tuesday doesn't bury the team: critical (CVSS 9+) flaws and
    anything with a real chance of exploitation (KEV / EPSS 0.10+). A merely "High" CVE with a low exploit score
    stays out; unscored CVEs are skipped until NVD analyses them (the next run sees them again)."""
    if item.cvss is not None and item.cvss >= 9:
        return Decision(
            "P0", f"CVSS {item.cvss}: critical flaw in a tool we use", "rule"
        )
    d = classify(item, epss[0] if epss else None, require_epss=True)
    return d if isinstance(d, Decision) else None


async def run_once() -> dict[str, int]:
    stats = {"terms": 0, "found": 0, "flagged": 0, "errors": 0}
    now = datetime.now(UTC)
    fmt = "%Y-%m-%dT%H:%M:%S.000"
    headers = {"User-Agent": "TicketHub-advisories/1.0"}
    if settings.NVD_API_KEY:
        headers["apiKey"] = settings.NVD_API_KEY
    pause = (
        0.7 if settings.NVD_API_KEY else 6.5
    )  # NVD: 50 requests/30s with a key, 5 without

    matched: dict[str, Item] = {}
    job.reset_slack_budget()
    async with db_manager.session_factory()() as session:
        assets = await load_matchers(session)
        async with httpx.AsyncClient(timeout=30, headers=headers) as http:
            for term in search_terms(assets):
                stats["terms"] += 1
                try:
                    r = await http.get(
                        _URL,
                        params={
                            "keywordSearch": term,
                            "keywordExactMatch": "",
                            "pubStartDate": (now - _WINDOW).strftime(fmt),
                            "pubEndDate": now.strftime(fmt),
                        },
                    )
                    r.raise_for_status()
                    items = parse_nvd(r.text)
                except Exception as exc:
                    stats["errors"] += 1
                    logger.warning(
                        "toolwatch_search_failed", term=term, error=str(exc)[:200]
                    )
                    await asyncio.sleep(pause)
                    continue
                for it in items:
                    stats["found"] += 1
                    # The search is a keyword hit; only keep it if our own matcher agrees it names our tool.
                    if match_tools(f"{it.title} {it.summary}", assets):
                        matched[it.guid] = it
                await asyncio.sleep(pause)
        # Exploit-likelihood for everything matched, in one pass (separate client: no NVD key sent to FIRST).
        async with httpx.AsyncClient(timeout=30) as http:
            epss = await job.fetch_epss(http, list(matched))
        for guid, it in matched.items():
            if (d := decide(it, epss.get(guid))) is not None:
                await job._store(session, it, d, epss.get(guid), SOURCE, assets)
                stats["flagged"] += 1
        await session.commit()
    return stats
