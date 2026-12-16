"""add owner to export targets

Revision ID: 5bfb1ae1aa5c
Revises: 332a89476218
Create Date: 2026-12-16 20:20:26.499812
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5bfb1ae1aa5c"
down_revision: str | Sequence[str] | None = "332a89476218"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "export_targets", sa.Column("owner_id", sa.Uuid(), nullable=True), schema="export"
    )
    op.create_index(
        "uq_export_targets_owner_id",
        "export_targets",
        ["owner_id"],
        unique=True,
        schema="export",
        postgresql_where=sa.text("owner_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_export_targets_owner_id",
        table_name="export_targets",
        schema="export",
        postgresql_where=sa.text("owner_id IS NOT NULL"),
    )
    op.drop_column("export_targets", "owner_id", schema="export")
