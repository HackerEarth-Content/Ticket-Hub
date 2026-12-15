"""adds access_members (super admin / support / infosec roles)

Revision ID: g2b8c4d6e907
Revises: f1a7b3c5d896
Create Date: 2026-12-15 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from core.config import settings

revision: str = "g2b8c4d6e907"
down_revision: str | Sequence[str] | None = "f1a7b3c5d896"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SUPER_ADMINS = [
    "sai.revanth@hackerearth.com",
    "sreejith@hackerearth.com",
    "shruti@hackerearth.com",
    "santhosh.v@hackerearth.com",
]


def upgrade() -> None:
    op.create_table(
        "access_members",
        sa.Column("email", sa.Text(), primary_key=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("added_by", sa.Text(), nullable=True),
        sa.Column(
            "added_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('super_admin','support','infosec')", name="ck_access_members_role"
        ),
    )
    conn = op.get_bind()
    insert = sa.text(
        "INSERT INTO access_members (email, role, added_by) VALUES (:e, :r, 'migration') ON CONFLICT DO NOTHING"
    )
    for email in SUPER_ADMINS:
        conn.execute(insert, {"e": email, "r": "super_admin"})
    # Keep everyone who can sign in today working (as support). The old ALLOWED_EMAILS list is the source; the
    # user table is used only when that list was empty (then anyone could sign in). It is never used otherwise, so
    # someone who was dropped from the list after signing in is not given access back.
    allowed = {
        e.strip().lower() for e in settings.ALLOWED_EMAILS.split(",") if e.strip()
    }
    for email in allowed:
        conn.execute(insert, {"e": email, "r": "support"})
    if not allowed:
        conn.execute(
            sa.text(
                "INSERT INTO access_members (email, role, added_by) "
                "SELECT lower(email), 'support', 'migration' FROM \"user\" ON CONFLICT DO NOTHING"
            )
        )


def downgrade() -> None:
    op.drop_table("access_members")
