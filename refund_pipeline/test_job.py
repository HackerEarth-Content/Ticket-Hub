import asyncio

from core.config import settings
from refund_pipeline import job

BILLING = {
    "account": "Acme Inc",
    "online_plan": True,
    "cancelled": True,
    "credits_used": True,
    "last_amount": "120.5",
    "invoice_no": "INV1",
    "invoice_pdf": "",
    "billing_period": "a to b",
}


class FakeSession:
    def __init__(self):
        self.added = []

    async def get(self, *_):
        return None

    def add(self, o):
        self.added.append(o)

    async def flush(self):
        pass


class FakeHS:
    def __init__(self, stage=job.FINANCE_STAGE_ID):
        self.stage, self.calls = stage, []

    async def get_ticket_stage(self, _):
        return self.stage

    async def update_ticket(self, tid, props):
        self.calls.append(("update", props))

    async def add_ticket_note(self, tid, body):
        self.calls.append(("note", body))

    async def fetch_dropdown_values(self, _):
        return {"Acme Inc"}


def run(billing, enabled, hs=None, email="a@b.co"):
    settings.REFUND_AUTOMATION_ENABLED = enabled

    async def fake(_):
        return billing

    job.get_billing_status = fake
    s, hs = FakeSession(), hs or FakeHS()
    asyncio.run(
        job.process_ticket(hs, s, {"id": "1", "properties": {"admin_email": email}}, {})
    )
    return next(o for o in s.added if hasattr(o, "outcome")), hs


def test_dry_run_makes_no_hubspot_calls():
    row, hs = run(BILLING, False)
    assert row.outcome == "approved" and row.dry_run and hs.calls == []


def test_pass_writes_fields_then_note():
    row, hs = run(BILLING, True)
    assert row.outcome == "approved" and not row.dry_run
    kind, props = hs.calls[0]
    assert (
        kind == "update"
        and props["automatically_approved"] == "Yes"
        and props["blackops_account_name"] == "Acme Inc"
    )
    assert hs.calls[1][0] == "note" and "Refund is valid" in hs.calls[1][1]


def test_fail_notes_then_moves_to_open_and_sets_no():
    row, hs = run({**BILLING, "last_amount": "999"}, True)
    assert row.outcome == "rejected" and row.failed_step.startswith(
        "Last billed amount"
    )
    assert [c[0] for c in hs.calls] == ["note", "update"]
    assert hs.calls[1][1] == {
        "automatically_approved": "No",
        "hs_pipeline_stage": job.OPEN_STAGE_ID,
    }


def test_unknown_account_and_missing_email_are_failures():
    assert run(None, True)[0].reason == "Admin account not found in Redash"
    assert run(None, True, email="")[0].reason == "No admin email on the ticket"


def test_ticket_that_left_finance_is_untouched():
    row, hs = run(BILLING, True, hs=FakeHS(stage="1"))
    assert row.outcome == "skipped" and hs.calls == []


def test_unknown_dropdown_name_uses_others():
    assert job._blackops_props("New Co", {"Acme Inc"}) == {
        "blackops_account_name": "Others",
        "other_blackops_account_name": "New Co",
    }


def test_injection_shaped_email_is_rejected_without_calling_redash():
    called = []

    async def boom(_):
        called.append(1)

    job.get_billing_status = boom
    settings.REFUND_AUTOMATION_ENABLED = False
    s = FakeSession()
    bad = 'x@y.com"; import os; os.system("id") #'
    asyncio.run(
        job.process_ticket(
            FakeHS(), s, {"id": "1", "properties": {"admin_email": bad}}, {}
        )
    )
    row = next(o for o in s.added if hasattr(o, "outcome"))
    assert (
        not called and row.outcome == "rejected" and "not a valid email" in row.reason
    )
