"""add api keys

Revision ID: 5307e3a5cfd1
Revises: 5bfb1ae1aa5c
Create Date: 2026-12-16 20:50:44.235132
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5307e3a5cfd1"
down_revision: str | Sequence[str] | None = "5bfb1ae1aa5c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("hint", sa.String(length=20), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name=op.f("fk_api_keys_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_api_keys_key_hash")),
        schema="identity",
    )
    op.create_index(
        op.f("ix_identity_api_keys_user_id"),
        "api_keys",
        ["user_id"],
        unique=False,
        schema="identity",
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_identity_api_keys_user_id"), table_name="api_keys", schema="identity")
    op.drop_table("api_keys", schema="identity")
