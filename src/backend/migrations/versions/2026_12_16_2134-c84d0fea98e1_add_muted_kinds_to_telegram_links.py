"""add muted kinds to telegram links

Revision ID: c84d0fea98e1
Revises: 5307e3a5cfd1
Create Date: 2026-12-16 21:34:58.237459
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c84d0fea98e1"
down_revision: str | Sequence[str] | None = "5307e3a5cfd1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "telegram_links",
        sa.Column(
            "muted",
            postgresql.ARRAY(sa.String(length=32)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        schema="notifications",
    )


def downgrade() -> None:
    op.drop_column("telegram_links", "muted", schema="notifications")
