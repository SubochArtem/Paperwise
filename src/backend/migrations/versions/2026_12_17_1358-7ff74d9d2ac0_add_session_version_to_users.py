"""add session version to users

Revision ID: 7ff74d9d2ac0
Revises: c84d0fea98e1
Create Date: 2026-12-17 13:58:16.304773
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7ff74d9d2ac0"
down_revision: str | Sequence[str] | None = "c84d0fea98e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("session_version", sa.Integer(), server_default="0", nullable=False),
        schema="identity",
    )


def downgrade() -> None:
    op.drop_column("users", "session_version", schema="identity")
