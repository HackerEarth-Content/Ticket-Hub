"""adds it_tools.watch_advisories and sharpens seeded advisory names

Revision ID: f1a7b3c5d896
Revises: e0f6a2b4c785
Create Date: 2026-12-15 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a7b3c5d896"
down_revision: str | Sequence[str] | None = "e0f6a2b4c785"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (tool name, aliases the first seed wrote, precise product names to use instead). Only rows still holding the
# first-seed aliases are touched, so anything edited in the tab is left alone.
_ALIASES = [
    (
        "Zoom",
        ["zoom workplace"],
        ["zoom workplace", "zoom meetings", "zoom client", "zoom rooms"],
    ),
    ("Slack", [], ["slack desktop", "slack technologies", "slack workspace"]),
    (
        "Office 365",
        ["microsoft office", "microsoft 365", "office 365"],
        [
            "microsoft office",
            "microsoft 365",
            "office 365",
            "microsoft word",
            "microsoft excel",
            "microsoft outlook",
            "microsoft powerpoint",
        ],
    ),
    (
        "Google workspace",
        ["gsuite", "g suite", "gmail"],
        ["google workspace", "gsuite", "g suite", "gmail", "google drive"],
    ),
    ("Trellix AV & DLP", ["trellix", "mcafee"], ["trellix"]),
    (
        "Sophos Firewall",
        ["sophos"],
        ["sophos firewall", "sophos xg", "sophos xgs", "sophos sfos"],
    ),
    (
        "Adobe Sign",
        ["adobe acrobat", "acrobat"],
        ["adobe acrobat", "acrobat reader", "acrobat dc", "adobe sign"],
    ),
    ("eSSL eTime Tracklite", [], ["essl etime", "etime tracklite"]),
]


def upgrade() -> None:
    op.add_column(
        "it_tools",
        sa.Column(
            "watch_advisories",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    # Advisory watching starts on for IT-managed software only; other departments' SaaS tools opt in from the tab.
    op.execute(
        "UPDATE it_tools SET watch_advisories = false WHERE department IS DISTINCT FROM 'IT'"
    )
    conn = op.get_bind()
    for name, old, new in _ALIASES:
        conn.execute(
            sa.text(
                "UPDATE it_tools SET aliases = :new WHERE name = :n AND aliases = :old"
            ).bindparams(
                sa.bindparam("new", new, type_=sa.ARRAY(sa.Text())),
                sa.bindparam("old", old, type_=sa.ARRAY(sa.Text())),
                sa.bindparam("n", name),
            )
        )


def downgrade() -> None:
    op.drop_column("it_tools", "watch_advisories")
