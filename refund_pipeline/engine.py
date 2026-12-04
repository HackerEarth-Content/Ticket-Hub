"""Rule engine for refund requests. Pure: takes the parsed Redash billing snapshot
(dashboard.billing.parse_billing) and returns per-rule results. The first failing rule
stops evaluation, matching the process spec (steps 2-5)."""

from __future__ import annotations

from typing import Any


def evaluate(
    billing: dict[str, Any], amount_limit: float
) -> tuple[bool, list[dict[str, Any]]]:
    """Returns (passed, steps). Each step: {"step", "label", "passed", "detail"}."""
    steps: list[dict[str, Any]] = []

    def rule(step: str, label: str, passed: bool, detail: str) -> bool:
        steps.append({"step": step, "label": label, "passed": passed, "detail": detail})
        return passed

    if not rule(
        "online_plan",
        "Account is on an online plan",
        billing["online_plan"],
        "On an online plan" if billing["online_plan"] else "Not on an online plan",
    ):
        return False, steps
    if not rule(
        "plan_cancelled",
        "Current plan is cancelled",
        billing["cancelled"],
        "Plan is cancelled" if billing["cancelled"] else "Plan is still active",
    ):
        return False, steps
    if not rule(
        "credits_used",
        "Credits used in the current billing cycle",
        billing["credits_used"],
        "Credits were used"
        if billing["credits_used"]
        else "No credits used this cycle",
    ):
        return False, steps
    try:
        amount = float(billing["last_amount"])
    except (TypeError, ValueError):
        rule(
            "amount_limit",
            f"Last billed amount is ${amount_limit:g} or less",
            False,
            f"Last billed amount is unreadable ({billing['last_amount']!r})",
        )
        return False, steps
    ok = amount <= amount_limit
    rule(
        "amount_limit",
        f"Last billed amount is ${amount_limit:g} or less",
        ok,
        f"Last billed ${amount:,.2f} "
        + ("is within the limit" if ok else f"exceeds the ${amount_limit:g} limit"),
    )
    return ok, steps
