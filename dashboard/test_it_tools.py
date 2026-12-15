from datetime import date

from core.orm import ItTool, ToolAdmin
from dashboard.it_tools import compute_alerts, match_tools

TODAY = date(2026, 12, 15)


def tool(**kw) -> ItTool:
    base = dict(
        name="X", owner="Sam", aliases=[], alerted={}, admins=[ToolAdmin(name="Sam")]
    )
    return ItTool(**{**base, **kw})


def steps(t):
    return {a["key"]: (a["step"], a["level"]) for a in compute_alerts(t, TODAY)}


def test_expiry_steps():
    assert steps(tool(license_expiry=date(2026, 12, 30))) == {
        "expiry": ("30d", "warn")
    }  # Trellix today
    assert steps(tool(license_expiry=date(2026, 12, 20)))["expiry"] == (
        "7d",
        "critical",
    )
    assert steps(tool(license_expiry=date(2026, 12, 14)))["expiry"] == (
        "expired",
        "critical",
    )
    assert steps(tool(license_expiry=date(2027, 2, 1)))["expiry"] == ("60d", "warn")
    assert steps(tool(license_expiry=date(2027, 9, 1))) == {}


def test_capacity_ignores_device_licenses_and_flags_full_pools():
    assert steps(tool(licenses_total=1, licenses_used=1)) == {}  # firewall
    assert steps(tool(licenses_total=70, licenses_used=63))["capacity"] == (
        "90pct",
        "warn",
    )
    assert steps(tool(licenses_total=45, licenses_used=45))["capacity"] == (
        "full",
        "critical",
    )
    assert steps(tool(licenses_total=126, licenses_used=122)) == {
        "capacity": ("90pct", "warn")
    }
    assert steps(tool(licenses_total=100, licenses_used=50)) == {}


def test_missing_owner_and_admin_are_ui_only():
    got = compute_alerts(tool(owner=None, admins=[]), TODAY)
    assert {a["key"] for a in got} == {"owner", "admin"} and not any(
        a["slack"] for a in got
    )


def test_match_tools_whole_word_and_aliases():
    assets = [
        ("Zoom", ["zoom"]),
        ("Office 365", ["microsoft office", "office 365"]),
        ("Gong", ["gong"]),
    ]
    assert match_tools("Zoom Workplace flaw lets attackers escalate", assets) == [
        "Zoom"
    ]
    assert match_tools("Microsoft Office RCE", assets) == ["Office 365"]
    assert match_tools("Zoomable gongs", assets) == []


def test_new_tool_needs_owner_department_and_an_administrator():
    import pytest
    from pydantic import ValidationError

    from api.dashboard_routes import AdminIn, ToolCreate

    ok = dict(
        name="Figma",
        department="Design",
        owner="Sam",
        admin=dict(name="Sam", email="sam@x.co"),
    )
    assert ToolCreate(**ok).admin.email == "sam@x.co"
    for bad in (
        {**ok, "owner": "  "},
        {**ok, "department": ""},
        {k: v for k, v in ok.items() if k != "admin"},
        {**ok, "admin": dict(name="Sam")},
        {**ok, "admin": dict(name="Sam", email="not-an-email")},
    ):
        with pytest.raises(ValidationError):
            ToolCreate(**bad)
    assert AdminIn(name=" Sam ", email="a@b.co").name == "Sam"


def test_audit_diff_only_reports_changed_fields():
    from dashboard.audit import diff

    assert diff({"owner": "A", "plan": "x"}, {"owner": "B", "plan": "x"}) == {
        "owner": ["A", "B"]
    }
    assert diff({"a": None}, {"a": None}) == {}


def test_aliases_replace_the_bare_name_and_unrelated_zoom_does_not_match():
    from dashboard.it_tools import tool_terms

    zoom = tool(name="Zoom", aliases=["zoom workplace", "Zoom Rooms"])
    assert tool_terms(zoom) == ["zoom workplace", "zoom rooms"]
    assert tool_terms(tool(name="Hubspot")) == ["hubspot"]
    assets = [("Zoom", tool_terms(zoom))]
    assert (
        match_tools("Foxit PDF Editor may perform reentrant zoom and layout", assets)
        == []
    )
    assert match_tools(
        "Zoom Workplace for Windows before 6.0 allows privilege escalation", assets
    ) == ["Zoom"]


def test_audit_scope_cannot_escape_its_kind():
    from sqlalchemy.dialects import postgresql

    from dashboard import audit

    class _S:
        sql = ""

        async def execute(self, q):
            _S.sql = str(
                q.compile(
                    dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
                )
            )
            return type("R", (), {"scalars": lambda self: []})()

    import asyncio

    asyncio.run(audit.list_events(_S(), "tool", "access:someone@x.com", 10))
    assert (
        "'tool:'" in _S.sql and "access:someone@x.com" in _S.sql
    )  # both filters apply, so this returns nothing
