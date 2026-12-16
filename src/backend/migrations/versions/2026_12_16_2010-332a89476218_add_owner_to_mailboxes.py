"""add owner to mailboxes

Revision ID: 332a89476218
Revises: 47aac6b2cf0a
Create Date: 2026-12-16 20:10:22.750594
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "332a89476218"
down_revision: str | Sequence[str] | None = "47aac6b2cf0a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mailboxes", sa.Column("owner_id", sa.Uuid(), nullable=True), schema="documents")
    op.create_index(
        "uq_mailboxes_owner_id",
        "mailboxes",
        ["owner_id"],
        unique=True,
        schema="documents",
        postgresql_where=sa.text("owner_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_mailboxes_owner_id",
        table_name="mailboxes",
        schema="documents",
        postgresql_where=sa.text("owner_id IS NOT NULL"),
    )
    op.drop_column("mailboxes", "owner_id", schema="documents")
