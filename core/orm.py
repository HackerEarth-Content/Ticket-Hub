"""SQLAlchemy ORM models. Schema changes are managed via Alembic migrations --
this module only declares the mapped classes, it never creates or alters tables.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any
from uuid import uuid4

from fastapi_users.db import SQLAlchemyBaseOAuthAccountTable, SQLAlchemyBaseUserTable
from sqlalchemy import (
    TIMESTAMP,
    Date,
    ForeignKey,
    Index,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    declared_attr,
    mapped_column,
    relationship,
    synonym,
)


class Base(DeclarativeBase):
    pass


class Ticket(Base):
    """A HubSpot ticket normalized for dashboard KPIs/charts."""

    __tablename__ = "tickets"
    # Nearly every dashboard query filters a created_at range and then
    # actionable/canonical_status -- one composite index serves them all.
    __table_args__ = (
        Index(
            "ix_tickets_created_status_actionable",
            "created_at",
            "canonical_status",
            "actionable",
        ),
    )

    ticket_id: Mapped[str] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(default="")

    pipeline_id: Mapped[str]
    pipeline_label: Mapped[str]
    stage_id: Mapped[str]
    stage_label: Mapped[str]
    canonical_status: Mapped[str]

    categories: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    primary_category: Mapped[str | None]
    module: Mapped[str]
    hubspot_module: Mapped[str | None]
    sub_category: Mapped[str | None]
    customer_name: Mapped[str | None] = mapped_column(index=True)
    event_name: Mapped[str | None] = mapped_column(index=True)
    other_event_name: Mapped[str | None]

    priority: Mapped[str | None]
    derived_priority: Mapped[str]
    priority_inferred: Mapped[bool] = mapped_column(default=False)
    ticket_validity: Mapped[str | None]

    owner_id: Mapped[str | None]
    owner_name: Mapped[str | None]
    owner_assigned_at: Mapped[datetime | None]
    source_type: Mapped[str | None]
    record_source: Mapped[str | None]
    reporter_contact_name: Mapped[str | None]
    slack_workflow: Mapped[str | None]
    slack_channel: Mapped[str | None]

    created_at: Mapped[datetime | None] = mapped_column(index=True)
    closed_at: Mapped[datetime | None] = mapped_column(index=True)
    last_modified_at: Mapped[datetime | None] = mapped_column(index=True)

    sla_first_response_status: Mapped[str | None]
    sla_close_status: Mapped[str | None]
    sla_met: Mapped[bool | None]

    final_resolution: Mapped[str | None]
    resolution_bucket: Mapped[str]
    actionable: Mapped[bool] = mapped_column(default=True)
    fcr: Mapped[bool | None]
    backline_engineer: Mapped[str | None] = mapped_column(index=True)
    backline_path: Mapped[str | None]
    jira_link: Mapped[str | None]

    time_to_close_hours: Mapped[float | None]
    time_to_first_agent_reply_hours: Mapped[float | None]
    time_to_first_rep_assignment_hours: Mapped[float | None]

    # stage_key -> {entered_at, exited_at, cumulative_hours}, see
    # hubspot_pipeline.stage_timing.STAGE_TIMING_STAGES.
    stage_timings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class CsatResponse(Base):
    """An email CSAT survey response (HubSpot Feedback Submissions, survey
    "Customer Satisfaction Survey - Support") -- replaces the old
    Ticket.csat_rating (hs_last_csat_rating) chat rollup, which had an
    unconfirmed rating scale. This survey's scale is confirmed via
    hs_response_group: 0=Detractor, 1=Passive, 2=Promoter.

    ticket_id/owner_id/owner_name are a best-effort match, not a HubSpot
    association -- see hubspot_pipeline.pipeline._match_ticket for why.
    """

    __tablename__ = "csat_responses"

    submission_id: Mapped[str] = mapped_column(primary_key=True)
    rating: Mapped[int]
    submitted_at: Mapped[datetime] = mapped_column(index=True)
    contact_id: Mapped[str | None]
    ticket_id: Mapped[str | None] = mapped_column(index=True)
    owner_id: Mapped[str | None]
    owner_name: Mapped[str | None]


class NpsResponse(Base):
    """A Wootric NPS survey response. Unlike CsatResponse, this isn't tied to
    a ticket -- NPS is a relationship-level survey, not a per-interaction one
    -- so it's scoped for KPIs by its own created_at (see dashboard.utils.get_nps).
    """

    __tablename__ = "nps_responses"

    response_id: Mapped[str] = mapped_column(primary_key=True)
    end_user_id: Mapped[str | None]
    email: Mapped[str | None]
    score: Mapped[int]
    text: Mapped[str | None]
    completed: Mapped[bool | None]
    excluded_from_calculations: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(index=True)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    properties: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class SyncCursor(Base):
    """Tracks the last successful incremental-sync timestamp per data source."""

    __tablename__ = "sync_cursors"

    key: Mapped[str] = mapped_column(primary_key=True)
    last_synced_at: Mapped[datetime]


class MetricSnapshot(Base):
    """Precomputed Frontline Metric Dashboard numbers, one row per period
    (e.g. "custom:2026-11-01:2026-11-30"). Written after each sync; the API
    only reads these, so its cost no longer grows with ticket volume."""

    __tablename__ = "metric_snapshots"

    period: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )


class DashboardLink(Base):
    """A user-added name+URL shortcut shown on a dashboard card (currently
    just the Frontline Metric Dashboard's "Links" button) -- editable and
    deletable in place."""

    __tablename__ = "dashboard_links"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str]
    url: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )


class FrontlineAgent(Base):
    """A support agent shown on the "Frontline Agents" shift roster --
    editable in place (add/remove/edit), same as DashboardLink. The roster
    is the single source of truth for who's on shift: the live-status strip
    derives "who's active now" from this table + AgentShift rather than
    keeping a separate status flag that could drift out of sync."""

    __tablename__ = "frontline_agents"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str]
    email: Mapped[str]
    phone: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )


class AgentShift(Base):
    """One day's shift for one agent (7 rows/agent, one per day_of_week).
    start_time/end_time are IST wall-clock times (Asia/Kolkata, same
    convention as dashboard.utils._IST) -- end_time < start_time means the
    shift crosses midnight (e.g. 16:00-01:00)."""

    __tablename__ = "agent_shifts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("frontline_agents.id", ondelete="CASCADE")
    )
    day_of_week: Mapped[int]  # 0=Monday .. 6=Sunday
    is_week_off: Mapped[bool] = mapped_column(default=False)
    # A holiday (e.g. a public holiday) is off-shift like a week-off, but
    # tracked separately so the roster can tell "doesn't normally work this
    # day" apart from "would normally work, but not this particular day".
    is_holiday: Mapped[bool] = mapped_column(default=False)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)


class OAuthAccount(SQLAlchemyBaseOAuthAccountTable[str], Base):
    id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        default=lambda: str(uuid4()),
        server_default=text("uuid_generate_v4()::text"),
    )

    @declared_attr
    def user_id(cls) -> Mapped[str]:
        return mapped_column(
            Text, ForeignKey("user.user_id", ondelete="CASCADE"), nullable=False
        )


class User(SQLAlchemyBaseUserTable[str], Base):
    __tablename__ = "user"

    id: Mapped[str] = mapped_column(
        "user_id",
        Text,
        primary_key=True,
        default=lambda: str(uuid4()),
        server_default=text("uuid_generate_v4()::text"),
    )
    name: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )

    # We can keep this synonym or remove it if id maps to user_id column
    user_id = synonym("id")

    oauth_accounts: Mapped[list[OAuthAccount]] = relationship(
        "OAuthAccount", lazy="joined", cascade="all, delete-orphan"
    )


class RefundRequest(Base):
    """One row per refund-request ticket the refund auto-review has looked at."""

    __tablename__ = "refund_requests"

    ticket_id: Mapped[str] = mapped_column(primary_key=True)
    subject: Mapped[str | None]
    admin_email: Mapped[str | None]
    account_name: Mapped[str | None]
    entered_finance_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True)
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    processed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    # approved | rejected | error_retrying
    outcome: Mapped[str]
    failed_step: Mapped[str | None]
    reason: Mapped[str | None]
    dry_run: Mapped[bool] = mapped_column(server_default=text("true"))
    # Redash values + per-rule results, kept as a snapshot of what the decision was based on.
    billing: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    steps: Mapped[list[Any] | None] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    last_error: Mapped[str | None]

    __table_args__ = (
        Index("ix_refund_requests_entered_finance_at", "entered_finance_at"),
    )


class RefundRequestEvent(Base):
    """Audit log: every action the refund auto-review takes on a ticket."""

    __tablename__ = "refund_request_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("refund_requests.ticket_id", ondelete="CASCADE")
    )
    at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    event: Mapped[str]
    detail: Mapped[str | None]

    __table_args__ = (Index("ix_refund_request_events_ticket_id", "ticket_id"),)


class Advisory(Base):
    """A security advisory flagged P0/P1 by advisory_pipeline. Unflagged items are never stored;
    the primary key (CVE id, else "<source>:<guid>") is the cross-source dedupe."""

    __tablename__ = "advisories"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    url: Mapped[str | None]
    priority: Mapped[str]  # P0 | P1
    reason: Mapped[str | None]
    method: Mapped[str]  # rule | ai | source_tier
    kev: Mapped[bool] = mapped_column(server_default=text("false"))
    cvss: Mapped[float | None]
    epss: Mapped[float | None]
    epss_percentile: Mapped[float | None]
    cve_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    # [{"source": id, "name": label, "url": link}] -- one entry per source that reported it.
    sources: Mapped[list[Any]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    # Names of our own IT tools (it_tools) this advisory mentions -- set at flag time.
    affected_tools: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    published_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    first_flagged_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    slack_posted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    status: Mapped[str] = mapped_column(
        server_default=text("'open'")
    )  # open | acknowledged | resolved
    note: Mapped[str | None]
    actioned_by: Mapped[str | None]
    actioned_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))

    __table_args__ = (
        Index("ix_advisories_first_flagged_at", "first_flagged_at"),
        Index("ix_advisories_status", "status"),
    )


class AdvisorySource(Base):
    """One row per polled feed, updated in place (no run history) -- drives the feed-health strip
    and the "silent for 14 days" alert."""

    __tablename__ = "advisory_sources"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    tier: Mapped[str]
    first_seen_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    last_ok_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    last_item_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    last_error: Mapped[str | None]
    health_alerted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))


class ItTool(Base):
    """One row per tool/service in the IT Access Control Matrix (the same tool can appear once per department).
    Edited live from the IT tools tab; `alerted` remembers which license/capacity alerts were already sent."""

    __tablename__ = "it_tools"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    department: Mapped[str | None]
    owner: Mapped[str | None]
    description: Mapped[str | None]
    licensing: Mapped[str | None]  # Licensed | (blank)
    default_access: Mapped[str | None]
    access_type: Mapped[str | None]  # SSO | ...
    approver: Mapped[str | None]  # approver for additional access
    vendor: Mapped[str | None]
    plan: Mapped[str | None]  # e.g. "Slack Business plus"
    license_term: Mapped[str | None]  # yearly | 3 yrs | lifetime
    users_list_url: Mapped[str | None]  # link to the tool's member list (sheet/drive)
    # Whether security advisories are matched against this tool and searched for it by name.
    watch_advisories: Mapped[bool] = mapped_column(server_default=text("true"))
    remarks: Mapped[str | None]
    license_expiry: Mapped[date | None] = mapped_column(Date)
    licenses_total: Mapped[int | None]
    licenses_used: Mapped[int | None]
    # Extra product names to recognise in advisories (e.g. "microsoft office" for "Office 365").
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    alerted: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    updated_by: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )

    admins: Mapped[list[ToolAdmin]] = relationship(
        back_populates="tool", cascade="all, delete-orphan", order_by="ToolAdmin.id"
    )


class ToolAdmin(Base):
    """A person holding an administrative role on a tool (Owner, Super Admin, Workspace owner...)."""

    __tablename__ = "tool_admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    tool_id: Mapped[int] = mapped_column(
        ForeignKey("it_tools.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    email: Mapped[str | None]
    role: Mapped[str | None]

    tool: Mapped[ItTool] = relationship(back_populates="admins")


class AuditLog(Base):
    """Who changed what, when. Written in the same transaction as the change it describes, so a change can never
    exist without its log line. `scope` groups related events ("tool:12" covers the tool and its administrators,
    "advisory:CVE-..." an advisory's triage)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
    actor: Mapped[str]  # user email, or "system"
    scope: Mapped[str]
    entity: Mapped[str]  # tool | tool_admin | advisory
    entity_name: Mapped[str]
    action: Mapped[
        str
    ]  # create | update | delete | acknowledge | resolve | reopen | alert_sent
    changes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )  # {field: [old, new]}
    note: Mapped[str | None]

    __table_args__ = (Index("ix_audit_log_scope_at", "scope", "at"),)


class AccessMember(Base):
    """Who may sign in and what they see: super_admin (everything, and manages this list), support (support
    dashboards) or infosec (security advisories and IT tools). The table is the only source of truth, so removing a
    row revokes access on the very next request."""

    __tablename__ = "access_members"

    email: Mapped[str] = mapped_column(Text, primary_key=True)  # lower-case
    role: Mapped[str]
    added_by: Mapped[str | None]
    added_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
