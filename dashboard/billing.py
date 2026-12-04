"""Billing snapshot for a recruiter admin email, from Redash query 6236 (copy of 6235; "Admin account" is the company name only)."""

from __future__ import annotations

from typing import Any

from core.redash import run_query

BILLING_QUERY_ID = 6236

# Redash column title -> field name. Titles are the query's own, so a rename there breaks parsing loudly.
_COLUMNS = {
    "Admin account": "account",
    "Whether the account is on an online plan (Yes/No)": "online_plan",
    "Whether the current plan is cancelled (Yes/No)": "cancelled",
    "Last billed amount": "last_amount",
    "Last billed invoice no.": "invoice_no",
    "Last billed invoice PDF": "invoice_pdf",
    "Last billing period": "billing_period",
    "Whether the credits have been used during the current billing cycle (Yes/No)": "credits_used",
}
_BOOLS = {"online_plan", "cancelled", "credits_used"}


def parse_billing(result: dict[str, Any]) -> dict[str, Any] | None:
    """None when the email is unknown (the query then returns a single 'Note' row)."""
    rows = result["rows"]
    if not rows or "Note" in rows[0]:
        return None
    row = rows[0]
    out = {field: row[title] for title, field in _COLUMNS.items()}
    for f in _BOOLS:
        out[f] = out[f] == "Yes"
    return out


async def get_billing_status(
    admin_email: str, max_age: int = 3600
) -> dict[str, Any] | None:
    # max_age: Redash runs are slow, so accept a result up to an hour old.
    return parse_billing(
        await run_query(
            BILLING_QUERY_ID, {"Admin_Email": admin_email.strip()}, max_age=max_age
        )
    )
