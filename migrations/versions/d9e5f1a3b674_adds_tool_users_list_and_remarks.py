"""adds it_tools.users_list_url and remarks

Revision ID: d9e5f1a3b674
Revises: c8d4e0f2a563
Create Date: 2026-12-15 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9e5f1a3b674"
down_revision: str | Sequence[str] | None = "c8d4e0f2a563"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("it_tools", sa.Column("users_list_url", sa.String()))
    op.add_column("it_tools", sa.Column("remarks", sa.String()))


def downgrade() -> None:
    op.drop_column("it_tools", "remarks")
    op.drop_column("it_tools", "users_list_url")
