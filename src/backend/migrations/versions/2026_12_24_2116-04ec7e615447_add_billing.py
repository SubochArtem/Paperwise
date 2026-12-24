"""add billing

Revision ID: 04ec7e615447
Revises: 61ece1913add
Create Date: 2026-12-24 21:16:39.939374
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "04ec7e615447"
down_revision: str | Sequence[str] | None = "61ece1913add"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('CREATE SCHEMA IF NOT EXISTS "billing"')
    op.create_table(
        "balances",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.CheckConstraint("documents >= 0", name=op.f("ck_balances_documents_not_negative")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_balances")),
        schema="billing",
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("package", sa.String(length=50), nullable=False),
        sa.Column("price_usd", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("paid_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("provider_invoice_id", sa.String(length=200), nullable=True),
        sa.Column("payment_url", sa.String(length=2000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        schema="billing",
    )
    op.create_index(
        op.f("ix_billing_orders_user_id"), "orders", ["user_id"], unique=False, schema="billing"
    )
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["billing.orders.id"], name=op.f("fk_ledger_entries_order_id_orders")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
        sa.UniqueConstraint("document_id", name=op.f("uq_ledger_entries_document_id")),
        sa.UniqueConstraint("order_id", name=op.f("uq_ledger_entries_order_id")),
        schema="billing",
    )
    op.create_index(
        op.f("ix_billing_ledger_entries_user_id"),
        "ledger_entries",
        ["user_id"],
        unique=False,
        schema="billing",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_billing_ledger_entries_user_id"), table_name="ledger_entries", schema="billing"
    )
    op.drop_table("ledger_entries", schema="billing")
    op.drop_index(op.f("ix_billing_orders_user_id"), table_name="orders", schema="billing")
    op.drop_table("orders", schema="billing")
    op.drop_table("balances", schema="billing")
    op.execute('DROP SCHEMA "billing"')
