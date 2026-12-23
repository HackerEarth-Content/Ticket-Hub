"""In-process replacement for the crontab incremental-sync entry
(`*/5 * * * * ... hubspot_pipeline.run --incremental`) -- runs the same
sync inside the API server's own event loop via APScheduler instead of a
separate OS process, so it shows up in the normal server logs and doesn't
depend on this host's crontab being set up correctly.

Only safe with a single server process -- run with multiple uvicorn/gunicorn
workers (or multiple replicas) and each one starts its own scheduler,
causing redundant concurrent syncs. Fine today (see main.py, plain
`uvicorn main:app`, no --workers); revisit with a lock (e.g. a Postgres
advisory lock) if that ever changes.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from advisory_pipeline import job as advisory_job
from advisory_pipeline import tool_watch, weekly
from core.config import settings
from dashboard import cache as dashboard_cache
from dashboard import frontline_metric_dashboard, it_tools
from hubspot_pipeline import pipeline
from refund_pipeline import job as refund_job
from wootric_pipeline import pipeline as wootric_pipeline

logger = structlog.get_logger(__name__)

_INTERVAL_MINUTES = 10
_JOB_ID = "incremental_sync"

# Doesn't need incremental-sync freshness -- just needs to catch pipeline
# drift (see pipeline.reconcile_pipeline_scope) before it's noticed.
_RECONCILE_INTERVAL_MINUTES = 60
_RECONCILE_JOB_ID = "pipeline_reconciliation"


_REFUND_INTERVAL_MINUTES = 5
_REFUND_JOB_ID = "refund_review"


_ADVISORY_INTERVAL_MINUTES = (
    15  # each feed has its own cadence (advisory_pipeline.sources); this is the tick
)
_ADVISORY_JOB_ID = "advisory_poll"
_TOOL_ALERT_JOB_ID = "it_tool_alerts"
_TOOL_WATCH_JOB_ID = "tool_watch"
_WEEKLY_JOB_ID = "advisory_weekly_summary"


async def _tool_alerts_once() -> None:
    try:
        logger.info("it_tool_alerts_complete", **await it_tools.run_alerts())
    except Exception:
        logger.exception("it_tool_alerts_failed")


async def _tool_watch_once() -> None:
    try:
        logger.info("tool_watch_complete", **await tool_watch.run_once())
    except Exception:
        logger.exception("tool_watch_failed")


async def _weekly_once() -> None:
    try:
        if await weekly.run_once():
            logger.info("advisory_weekly_summary_sent")
    except Exception:
        logger.exception("advisory_weekly_summary_failed")


async def _advisory_once() -> None:
    try:
        logger.info("advisory_poll_complete", **await advisory_job.run_once())
    except Exception:
        logger.exception("advisory_poll_failed")


async def _refund_once() -> None:
    try:
        logger.info("refund_review_complete", **await refund_job.run_once())
    except Exception:
        logger.exception("refund_review_failed")


async def _sync_once() -> None:
    """Swallows and logs any exception -- APScheduler would otherwise just
    log the traceback itself, but this keeps the log line in the same
    structlog format as the rest of the app, and the same "small re-fetch
    overlap is fine" idempotency run_incremental relies on makes skipping a
    cycle harmless."""
    try:
        ticket_stats = await pipeline.run_incremental()
        csat_stats = await pipeline.run_csat_incremental()
        nps_stats = await wootric_pipeline.run_incremental()
        logger.info(
            "incremental_sync_complete",
            tickets=ticket_stats,
            csat=csat_stats,
            nps=nps_stats,
        )
    except Exception:
        logger.exception("incremental_sync_failed")
        return

    # New data just landed -- don't keep serving the previous minute's numbers.
    dashboard_cache.clear()

    # Separate from the sync's try so a snapshot failure never masks (or is
    # masked by) a sync failure; stale snapshots just get retried next cycle.
    try:
        refreshed = await frontline_metric_dashboard.refresh_recent_snapshots()
        logger.info("metric_snapshots_refreshed", periods=refreshed)
    except Exception:
        logger.exception("metric_snapshots_refresh_failed")


async def _reconcile_once() -> None:
    try:
        stats = await pipeline.reconcile_pipeline_scope()
        logger.info("pipeline_reconciliation_complete", **stats)
    except Exception:
        logger.exception("pipeline_reconciliation_failed")


def start_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _sync_once,
        IntervalTrigger(minutes=_INTERVAL_MINUTES),
        id=_JOB_ID,
        next_run_time=datetime.now(
            UTC
        ),  # run immediately on startup, not after the first interval
        max_instances=1,  # don't overlap if a sync ever runs long
        coalesce=True,  # if we fall behind, run once on catch-up, not once per missed interval
    )
    scheduler.add_job(
        _reconcile_once,
        IntervalTrigger(minutes=_RECONCILE_INTERVAL_MINUTES),
        id=_RECONCILE_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _refund_once,
        IntervalTrigger(minutes=_REFUND_INTERVAL_MINUTES),
        id=_REFUND_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _tool_alerts_once,
        IntervalTrigger(hours=6),  # alerts dedupe by step, so repeats are silent
        id=_TOOL_ALERT_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    if settings.ADVISORY_POLLING_ENABLED:
        scheduler.add_job(
            _tool_watch_once,
            IntervalTrigger(
                hours=3
            ),  # exact-phrase NVD search per tool; rate-limited, so not every tick
            id=_TOOL_WATCH_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            _advisory_once,
            IntervalTrigger(minutes=_ADVISORY_INTERVAL_MINUTES),
            id=_ADVISORY_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            _weekly_once,
            IntervalTrigger(
                minutes=5
            ),  # no-op until Monday 09:00 IST and after it's sent
            id=_WEEKLY_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
    scheduler.start()
    return scheduler
