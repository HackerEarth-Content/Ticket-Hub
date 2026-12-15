"""adds it_tools, tool_admins and advisories.affected_tools

Revision ID: c8d4e0f2a563
Revises: b7c3d9e1f452
Create Date: 2026-12-15 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8d4e0f2a563"
down_revision: str | Sequence[str] | None = "b7c3d9e1f452"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "it_tools",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("department", sa.String()),
        sa.Column("owner", sa.String()),
        sa.Column("description", sa.String()),
        sa.Column("licensing", sa.String()),
        sa.Column("default_access", sa.String()),
        sa.Column("access_type", sa.String()),
        sa.Column("approver", sa.String()),
        sa.Column("vendor", sa.String()),
        sa.Column("plan", sa.String()),
        sa.Column("license_term", sa.String()),
        sa.Column("license_expiry", sa.Date()),
        sa.Column("licenses_total", sa.Integer()),
        sa.Column("licenses_used", sa.Integer()),
        sa.Column(
            "aliases",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "alerted",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.String()),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "tool_admins",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "tool_id",
            sa.Integer(),
            sa.ForeignKey("it_tools.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("email", sa.String()),
        sa.Column("role", sa.String()),
    )
    op.create_index("ix_tool_admins_tool_id", "tool_admins", ["tool_id"])
    op.add_column(
        "advisories",
        sa.Column(
            "affected_tools",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("advisories", "affected_tools")
    op.drop_index("ix_tool_admins_tool_id", table_name="tool_admins")
    op.drop_table("tool_admins")
    op.drop_table("it_tools")
