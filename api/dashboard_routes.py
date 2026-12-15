"""Dashboard routes. Thin -- all query/KPI logic lives in utils.py,
backline.py, and frontline.py."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import ROLES, role_of
from core.database import get_session
from core.users import current_active_user, current_active_user_optional
from dashboard import (
    access,
    advisories,
    audit,
    backline,
    customers,
    events,
    export,
    frontline,
    frontline_agents,
    frontline_metric_dashboard,
    it_tools,
    refund_requests,
    slack_issues,
    utils,
)
from hubspot_pipeline import pipeline as sync_pipeline

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


PeriodParam = Query(
    "week",
    pattern=r"^(today|yesterday|week|month|custom:\d{4}-\d{2}-\d{2}:\d{4}-\d{2}-\d{2})$",
)


@router.get("/refund-requests")
async def refund_requests_list(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await refund_requests.get_refund_requests(session, period)


@router.get("/advisories")
async def advisories_list(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    return await advisories.get_advisories(session, period)


class AdvisoryUpdate(BaseModel):
    status: str = Field(pattern="^(open|acknowledged|resolved)$")
    note: str | None = Field(default=None, max_length=1000)


@router.patch("/advisories/{advisory_id}")
async def advisory_update(
    advisory_id: str,
    body: AdvisoryUpdate,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    row = await advisories.update_advisory(
        session, advisory_id, body.status, body.note, user.email
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Advisory not found")
    return row


class ToolIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=200)
    owner: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    licensing: str | None = Field(default=None, max_length=50)
    default_access: str | None = Field(default=None, max_length=100)
    access_type: str | None = Field(default=None, max_length=50)
    approver: str | None = Field(default=None, max_length=200)
    vendor: str | None = Field(default=None, max_length=200)
    plan: str | None = Field(default=None, max_length=200)
    license_term: str | None = Field(default=None, max_length=50)
    users_list_url: str | None = Field(
        default=None, max_length=500, pattern=r"^https?://\S+$"
    )
    remarks: str | None = Field(default=None, max_length=500)
    license_expiry: date | None = None
    licenses_total: int | None = Field(default=None, ge=0)
    licenses_used: int | None = Field(default=None, ge=0)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    watch_advisories: bool = True


class AdminIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=200, pattern=r"^\S.*@.*\S$")
    role: str | None = Field(default=None, max_length=100)


class ToolCreate(ToolIn):
    """A new tool must come with its first administrator, so no tool is ever created unmanaged."""

    admin: AdminIn


@router.get("/audit")
async def audit_events(
    kind: str = Query(pattern="^(tool|advisory)$"),
    scope: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    """Change history for the IT tools tab (kind=tool) or advisory triage (kind=advisory); scope narrows it to one tool/advisory."""
    return await audit.list_events(session, kind, scope, limit)


@router.get("/it-tools")
async def it_tools_list(
    session: AsyncSession = Depends(get_session), user=Depends(access.require_infosec)
):
    return await it_tools.list_tools(session)


@router.post("/it-tools")
async def it_tools_create(
    body: ToolCreate,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    fields = body.model_dump(exclude={"admin"})
    return await it_tools.save_tool(
        session, None, fields, user.email, admins=[body.admin.model_dump()]
    )


@router.put("/it-tools/{tool_id}")
async def it_tools_update(
    tool_id: int,
    body: ToolIn,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    row = await it_tools.save_tool(session, tool_id, body.model_dump(), user.email)
    if row is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return row


@router.delete("/it-tools/{tool_id}")
async def it_tools_delete(
    tool_id: int,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    await it_tools.delete_tool(session, tool_id, user.email)
    return {"ok": True}


@router.post("/it-tools/{tool_id}/admins")
async def it_tool_admin_add(
    tool_id: int,
    body: AdminIn,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    row = await it_tools.save_admin(
        session, tool_id, None, body.model_dump(), user.email
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return row


@router.put("/it-tools/admins/{admin_id}")
async def it_tool_admin_update(
    admin_id: int,
    body: AdminIn,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    row = await it_tools.save_admin(
        session, None, admin_id, body.model_dump(), user.email
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Administrator not found")
    return row


@router.delete("/it-tools/admins/{admin_id}")
async def it_tool_admin_delete(
    admin_id: int,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_infosec),
):
    row = await it_tools.delete_admin(session, admin_id, user.email)
    if row is None:
        raise HTTPException(status_code=404, detail="Administrator not found")
    return row


@router.get("/live/today")
async def live_today(session: AsyncSession = Depends(get_session)):
    return await utils.get_live_today(session)


@router.get("/summary")
async def summary(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_summary(session, period)


@router.get("/volume/trend")
async def volume_trend(
    granularity: str = Query("day", pattern="^(hour|day|week|month)$"),
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
):
    return await utils.get_volume_trend(session, granularity, period)


@router.get("/distribution/module")
async def distribution_module(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_module_distribution(session, period)


@router.get("/distribution/module/tickets")
async def distribution_module_tickets(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await utils.get_module_tickets(session, period)


@router.get("/distribution/source")
async def distribution_source(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_source_distribution(session, period)


@router.get("/distribution/status")
async def distribution_status(
    period: str = PeriodParam,
    pipeline_id: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    return await utils.get_status_distribution(session, period, pipeline_id)


@router.get("/distribution/status/tickets")
async def distribution_status_tickets(
    period: str = PeriodParam,
    pipeline_id: str | None = None,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await utils.get_status_tickets(session, period, pipeline_id)


@router.get("/distribution/stage")
async def distribution_stage(
    period: str = PeriodParam,
    pipeline_id: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    """Granular per-stage breakdown (e.g. "Pending on Engineering" vs
    "Pending on BE/AE") that /distribution/status collapses into "Pending"."""
    return await utils.get_stage_distribution(session, period, pipeline_id)


@router.get("/kpis/mttr")
async def kpis_mttr(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_median_resolution_time_by_priority(session, period)


@router.get("/kpis/sla")
async def kpis_sla(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_sla_kpis(session, period)


@router.get("/kpis/csat")
async def kpis_csat(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_csat(session, period)


@router.get("/quality/unmatched-csat")
async def quality_unmatched_csat(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await utils.get_unmatched_csat_responses(session, period)


@router.get("/kpis/nps")
async def kpis_nps(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_nps(session, period)


@router.get("/kpis/agents")
async def kpis_agents(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await utils.get_agent_kpis(session, period)


@router.get("/kpis/data-quality")
async def kpis_data_quality(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await utils.get_data_quality(session, period)


@router.get("/backline/overview")
async def backline_overview(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await backline.get_backline_overview(session, period)


@router.get("/backline/ae-performance")
async def backline_ae_performance(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await backline.get_backline_ae_performance(session, period)


@router.get("/backline/escalations")
async def backline_escalations(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await backline.get_backline_escalations(session, period)


@router.get("/backline/stage-timing")
async def backline_stage_timing(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await backline.get_backline_stage_timing(session, period)


@router.get("/frontline/frt")
async def frontline_frt(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(current_active_user_optional),
):
    """`by_owner` breaks out named agents -- only included for logged-in
    team members, not the org-wide aggregate consumers of this endpoint."""
    result = await frontline.get_frontline_frt(session, period)
    if user is None:
        result.pop("by_owner", None)
    return result


@router.get("/frontline/module-sla/export")
async def frontline_module_sla_export(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    content = await export.build_module_sla_workbook(session, period)
    filename = f"sla-by-module-{period.replace(':', '_')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/frontline/fcr")
async def frontline_fcr(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await frontline.get_frontline_fcr(session, period)


@router.get("/frontline/resolution-ownership")
async def frontline_resolution_ownership(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await frontline.get_frontline_resolution_ownership(session, period)


@router.get("/frontline/metric-dashboard")
async def frontline_metric_dashboard_route():
    """Quarterly FRT/FCR/TTR/CSAT/NPS/ownership rollup -- always the current
    rolling 4-quarter window, not period-scoped like the rest of this API.
    Manages its own (many, concurrent) sessions rather than taking the usual
    injected one -- see frontline_metric_dashboard.py for why."""
    return await frontline_metric_dashboard.get_frontline_metric_dashboard()


@router.get("/frontline/metric-dashboard/links")
async def frontline_metric_dashboard_links(
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await frontline_metric_dashboard.list_dashboard_links(session)


@router.post("/frontline/metric-dashboard/links")
async def create_frontline_metric_dashboard_link(
    name: str = Body(...),
    url: str = Body(...),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await frontline_metric_dashboard.add_dashboard_link(session, name, url)


@router.put("/frontline/metric-dashboard/links/{link_id}")
async def update_frontline_metric_dashboard_link(
    link_id: int,
    name: str = Body(...),
    url: str = Body(...),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    updated = await frontline_metric_dashboard.update_dashboard_link(
        session, link_id, name, url
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Link not found")
    return updated


@router.delete("/frontline/metric-dashboard/links/{link_id}")
async def delete_frontline_metric_dashboard_link(
    link_id: int,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    await frontline_metric_dashboard.delete_dashboard_link(session, link_id)
    return {"ok": True}


@router.get("/frontline/agents")
async def frontline_agents_list(
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    """The full roster -- every agent's email, phone number and full week
    schedule. Stays behind login (powers the Frontline Agents tab only);
    see frontline_agents_on_shift below for the public "who's on shift"
    strip, which exposes far less."""
    return await frontline_agents.list_agents(session)


@router.get("/frontline/on-shift")
async def frontline_agents_on_shift(session: AsyncSession = Depends(get_session)):
    """Public, unlike frontline_agents_list above -- computed server-side so
    it only ever returns the name/email/phone of agents on shift *right
    now*, never a full schedule or an off-shift agent's contact info."""
    return await frontline_agents.list_on_shift_now(session)


@router.post("/frontline/agents")
async def frontline_agents_create(
    name: str = Body(...),
    email: str = Body(...),
    phone: str | None = Body(None),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await frontline_agents.add_agent(session, name, email, phone)


@router.put("/frontline/agents/{agent_id}")
async def frontline_agents_update(
    agent_id: int,
    name: str = Body(...),
    email: str = Body(...),
    phone: str | None = Body(None),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    updated = await frontline_agents.update_agent(session, agent_id, name, email, phone)
    if updated is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return updated


@router.delete("/frontline/agents/{agent_id}")
async def frontline_agents_delete(
    agent_id: int,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    await frontline_agents.delete_agent(session, agent_id)
    return {"ok": True}


@router.put("/frontline/agents/{agent_id}/shifts")
async def frontline_agents_set_shifts(
    agent_id: int,
    shifts: list[dict] = Body(..., embed=True),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    updated = await frontline_agents.set_agent_shifts(session, agent_id, shifts)
    if updated is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return updated


@router.post("/frontline/agents/swap")
async def frontline_agents_swap(
    agent_a_id: int = Body(...),
    agent_b_id: int = Body(...),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    result = await frontline_agents.swap_agent_shifts(session, agent_a_id, agent_b_id)
    if result is None:
        raise HTTPException(
            status_code=404, detail="Agent not found or same agent twice"
        )
    return result


@router.get("/frontline/metric-dashboard/export")
async def frontline_metric_dashboard_export():
    """Single-sheet Excel of the whole card -- every group, every quarter,
    same numbers as the on-screen table, not period-scoped (the card itself
    isn't either)."""
    content = await export.build_frontline_metric_dashboard_workbook()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="frontline-metric-dashboard.xlsx"'
        },
    )


@router.get("/quality/anomalies")
async def quality_anomalies(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await frontline.get_data_anomalies(session, period)


@router.get("/quality/uncategorized")
async def quality_uncategorized(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    return await frontline.get_uncategorized_tickets(session, period)


@router.get("/customers/volume")
async def customers_volume(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await customers.get_customer_ticket_volume(session, period)


@router.get("/customers/names")
async def customer_names(session: AsyncSession = Depends(get_session)):
    """Full distinct customer/account name list -- feeds the "tickets by
    customer" export's company picker, unlike /customers/volume's top-15."""
    return await customers.get_customer_names(session)


@router.get("/events/names")
async def event_names(session: AsyncSession = Depends(get_session)):
    """Full distinct event name list -- feeds the event export's dropdown."""
    return await events.get_event_names(session)


@router.get("/events/volume")
async def events_volume(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await events.get_event_ticket_volume(session, period)


@router.get("/events/export/tickets")
async def events_export_tickets(
    event_name: str, session: AsyncSession = Depends(get_session)
):
    """Ticket-level Excel for one event, all-time (see build_event_ticket_detail_workbook)."""
    content = await export.build_event_ticket_detail_workbook(session, event_name)
    safe_name = "".join(c if c.isalnum() else "_" for c in event_name)
    filename = f"event-tickets-{safe_name}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/customers/export/tickets")
async def customers_export_tickets(
    customer_name: str,
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
):
    """Ticket-level Excel for one customer -- shares /customers/export's
    (open) gating, same tab."""
    content = await export.build_customer_ticket_detail_workbook(
        session, customer_name, period
    )
    safe_name = "".join(c if c.isalnum() else "_" for c in customer_name)
    filename = f"customer-tickets-{safe_name}-{period.replace(':', '_')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/customers/export/by-list")
async def customers_export_by_list(
    names: list[str] = Body(..., embed=True),
    session: AsyncSession = Depends(get_session),
):
    """Excel report for a free-text list of company names, matched
    best-effort against ticket customer_name values -- shares the tab's
    (open) gating, same as the other two customer export routes."""
    content = await export.build_customer_list_workbook(session, names)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="customer-list-report.xlsx"'
        },
    )


@router.get("/customers/export")
async def customers_export(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    """Excel of per-customer issue counts -- same aggregate the Customers tab
    shows, so it shares that tab's (open) gating rather than /export's."""
    content = await export.build_customer_counts_workbook(session, period)
    filename = f"customer-issues-{period.replace(':', '_')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/customers/status")
async def customers_status(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await customers.get_customer_status_breakdown(session, period)


@router.get("/customers/details")
async def customers_details(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await customers.get_customer_details(session, period)


@router.get("/nps/export")
async def nps_export(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    """Excel of NPS responses -- shown on the (open) overview tab, so it
    shares that tab's gating rather than /export's."""
    content = await export.build_nps_workbook(session, period)
    filename = f"nps-report-{period.replace(':', '_')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/slack/issues")
async def slack_issues_route(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await slack_issues.get_slack_issues(session, period)


@router.get("/slack/workflow-issues")
async def slack_workflow_issues_route(
    period: str = PeriodParam, session: AsyncSession = Depends(get_session)
):
    return await slack_issues.get_slack_workflow_breakdown(session, period)


@router.get("/export")
async def export_workbook(
    period: str = PeriodParam,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_support),
):
    """Excel download of the period's raw tickets + the same KPI numbers the
    dashboard cards show -- gated behind sign-in like the other ticket-level
    drill-downs (module/status tickets, agent KPIs), since it's row-level
    detail with owner attribution, not the org-wide aggregate view."""
    content = await export.build_export_workbook(session, period)
    filename = f"helpdesk-export-{period.replace(':', '_')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/meta/sync-status")
async def sync_status(session: AsyncSession = Depends(get_session)):
    return await utils.get_sync_status(session)


@router.get("/meta/pipelines")
async def pipelines(session: AsyncSession = Depends(get_session)):
    """Pipeline ID -> label lookup, so /distribution/status and
    /distribution/stage's pipeline_id filter doesn't require memorizing
    HubSpot's numeric pipeline IDs."""
    return await utils.get_pipelines(session)


@router.post("/meta/sync-now")
async def sync_now(session: AsyncSession = Depends(get_session)):
    """Runs the same incremental sync the cron job runs, on demand.
    Synchronous -- a normal incremental run takes a few seconds, so no
    background task queue is needed for this."""
    stats = await sync_pipeline.run_incremental()
    status = await utils.get_sync_status(session)
    return {"sync_stats": stats, **status}


# --- Access management (profile page) ---------------------------------------------------------------------------


class MemberIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=254)
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")


class RoleIn(BaseModel):
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")


@router.get("/access/me")
async def access_me(
    session: AsyncSession = Depends(get_session), user=Depends(current_active_user)
):
    """The signed-in user and their role (null = signed in but no longer on the access list)."""
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": await role_of(session, user.email),
    }


@router.get("/access")
async def access_list(
    session: AsyncSession = Depends(get_session), user=Depends(access.require_super)
):
    return await access.list_members(session)


@router.post("/access")
async def access_add(
    body: MemberIn,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_super),
):
    await access.add_member(session, body.email, body.role, user.email)
    return await access.list_members(session)


@router.put("/access/{email}")
async def access_set_role(
    email: str,
    body: RoleIn,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_super),
):
    await access.set_role(session, email, body.role, user.email)
    return await access.list_members(session)


@router.delete("/access/{email}")
async def access_remove(
    email: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_super),
):
    await access.remove_member(session, email, user.email)
    return await access.list_members(session)


@router.get("/access-audit")
async def access_audit(
    limit: int = Query(default=30, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user=Depends(access.require_super),
):
    return await audit.list_events(session, "access", None, limit)
