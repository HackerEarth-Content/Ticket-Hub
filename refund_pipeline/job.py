"""Refund auto-review job. Finds Support tickets in "Pending on Finance" with refund_request = Yes,
looks the admin up in Redash (query 6236), runs the rule engine and, when REFUND_AUTOMATION_ENABLED,
writes the outcome back to HubSpot:
  - fail -> note with the failed step, automatically_approved = No, ticket moved to Open
  - pass -> billing fields + automatically_approved = Yes, then a note; ticket stays in Finance
Redash/HubSpot errors never move a ticket -- they're logged and retried on the next run.
With the flag off (default) decisions are only recorded (dry run)."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Any

import structlog

from core.config import settings
from core.database import db_manager
from core.orm import RefundRequest, RefundRequestEvent
from core.redash import RedashError
from dashboard.billing import get_billing_status, is_valid_admin_email
from hubspot_pipeline.client import HubSpotClient
from refund_pipeline.engine import evaluate

logger = structlog.get_logger(__name__)

FINANCE_STAGE_ID = (
    "1266321680"  # Pending on Finance (Support pipeline), verified 2026-12-04
)
OPEN_STAGE_ID = "1"
_ENTERED_FINANCE_PROP = f"hs_v2_date_entered_{FINANCE_STAGE_ID}"
_FINAL = ("approved", "rejected")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)


def _blackops_props(name: str, options: set[str]) -> dict[str, str]:
    """blackops_account_name is a dropdown: an unknown value would make HubSpot reject the whole update,
    so fall back to the existing "Others" + free-text convention (see hubspot_pipeline/customer_map.py)."""
    exact = {o.casefold(): o for o in options}.get(name.casefold())
    if exact:
        return {"blackops_account_name": exact}
    return {"blackops_account_name": "Others", "other_blackops_account_name": name}


def _note(
    passed: bool,
    steps: list[dict[str, Any]],
    billing: dict[str, Any] | None,
    reason: str | None,
) -> str:
    if passed and billing:
        rows = [
            ("Last billed amount", f"${float(billing['last_amount']):,.2f}"),
            ("Invoice number", billing["invoice_no"]),
            ("Last billing period", billing["billing_period"]),
            ("Admin account name", billing["account"]),
        ]
        body = "".join(f"<li><b>{k}:</b> {escape(str(v))}</li>" for k, v in rows)
        return (
            f"<p>Refund is valid and progress for further process.</p><ul>{body}</ul>"
        )
    failed = steps[-1]["label"] if steps else "Admin account lookup"
    return f"<p>Refund auto-review failed at: <b>{escape(failed)}</b>.</p><p>Exit reason: {escape(reason or '')}</p>"


async def process_ticket(
    hs: HubSpotClient, session, ticket: dict, options_cache: dict[str, set[str]]
) -> None:
    tid = ticket["id"]
    props = ticket.get("properties", {})
    email = (props.get("admin_email") or "").strip()
    enabled = settings.REFUND_AUTOMATION_ENABLED

    row = await session.get(RefundRequest, tid)
    if (
        row
        and row.outcome in _FINAL
        and row.admin_email == email
        and not (row.dry_run and enabled)
    ):
        return  # already decided for this email; a dry-run decision is redone once writes are enabled
    if row is None:
        row = RefundRequest(
            ticket_id=tid,
            outcome="error_retrying",
            attempts=0,
            entered_finance_at=_parse_ts(props.get(_ENTERED_FINANCE_PROP)),
        )
        session.add(row)
        session.add(
            RefundRequestEvent(
                ticket_id=tid,
                event="detected",
                detail="In Pending on Finance with refund request = Yes",
            )
        )
        await session.flush()
    row.subject, row.admin_email, row.attempts = (
        props.get("subject"),
        email or None,
        row.attempts + 1,
    )

    def log(event: str, detail: str | None = None) -> None:
        session.add(RefundRequestEvent(ticket_id=tid, event=event, detail=detail))

    billing = None
    steps: list[dict[str, Any]] = []
    if not email:
        passed, reason = False, "No admin email on the ticket"
    elif not is_valid_admin_email(email):
        passed, reason = False, "Admin email on the ticket is not a valid email address"
    else:
        try:
            billing = await get_billing_status(email)
        except RedashError as e:
            row.outcome, row.last_error = "error_retrying", str(e)
            log("redash_error", str(e))
            return
        log(
            "redash_fetched",
            "Account found" if billing else "No account found for this admin email",
        )
        if billing is None:
            passed, reason = False, "Admin account not found in Redash"
        else:
            passed, steps = evaluate(billing, settings.REFUND_AMOUNT_LIMIT)
            reason = None if passed else steps[-1]["detail"]
            for s in steps:
                log(
                    "rule_passed" if s["passed"] else "rule_failed",
                    f"{s['label']}: {s['detail']}",
                )

    row.billing, row.steps, row.last_error = billing, steps, None
    row.account_name = (
        billing["account"] if billing else props.get("blackops_account_name")
    )
    row.failed_step = (
        None if passed else (steps[-1]["label"] if steps else "Admin account lookup")
    )
    row.reason = reason
    decided = "approved" if passed else "rejected"

    if not enabled:
        row.outcome, row.dry_run, row.processed_at = (
            decided,
            True,
            datetime.now(timezone.utc),
        )
        log("dry_run", f"Would be {decided}; no changes made in HubSpot")
        return

    try:
        if (
            await hs.get_ticket_stage(tid) != FINANCE_STAGE_ID
        ):  # an agent moved it meanwhile
            row.outcome, row.reason = (
                "skipped",
                "Ticket left Pending on Finance before the review finished",
            )
            log("skipped", row.reason)
            return
        note = _note(passed, steps, billing, reason)
        if passed:
            if (
                "blackops" not in options_cache
            ):  # 3.5k-option dropdown: fetch once per run
                options_cache["blackops"] = await hs.fetch_dropdown_values(
                    "blackops_account_name"
                )
            await hs.update_ticket(
                tid,
                {
                    "invoice_no": billing["invoice_no"],
                    "last_billing_amount": str(float(billing["last_amount"])),
                    "last_billing_period": billing["billing_period"],
                    "automatically_approved": "Yes",
                    **_blackops_props(billing["account"], options_cache["blackops"]),
                },
            )
            log(
                "ticket_updated", "Billing details filled, automatically approved = Yes"
            )
            await hs.add_ticket_note(tid, note)
            log("note_added", "Refund is valid and progress for further process")
        else:
            await hs.add_ticket_note(tid, note)
            log("note_added", f"Failed at: {row.failed_step}")
            await hs.update_ticket(
                tid,
                {"automatically_approved": "No", "hs_pipeline_stage": OPEN_STAGE_ID},
            )
            log("moved_to_open", "Automatically approved = No; ticket moved to Open")
    except (
        Exception
    ) as e:  # HubSpot write failed: leave the ticket in Finance, retry next run
        row.outcome, row.last_error = "error_retrying", str(e)[:500]
        log("hubspot_error", str(e)[:500])
        return
    row.outcome, row.dry_run, row.processed_at = (
        decided,
        False,
        datetime.now(timezone.utc),
    )


async def run_once() -> dict[str, int]:
    hs = HubSpotClient()
    tickets = await hs.search_refund_candidates(FINANCE_STAGE_ID, _ENTERED_FINANCE_PROP)
    stats = {"candidates": len(tickets)}
    options_cache: dict[str, set[str]] = {}
    async with db_manager.session_factory()() as session:
        for t in tickets:
            try:
                await process_ticket(hs, session, t, options_cache)
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception("refund_ticket_failed", ticket_id=t.get("id"))
    return stats
