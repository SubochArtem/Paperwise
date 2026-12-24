"""Manual billing operations: python -m app.modules.billing.cli settle ORDER_ID."""

import argparse
import asyncio
import sys
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.domain import OrderStatus
from app.modules.billing.features.receive_payment import apply_payment
from app.modules.billing.models import Order
from app.shared.config import get_settings
from app.shared.db import create_engine, create_session_factory
from app.shared.payments import PaymentState, PaymentUpdate


async def settle_order(session: AsyncSession, order_id: UUID) -> str:
    """Credits an order whose money arrived in a way the webhook does not count: a repeated
    deposit, or a transfer after the payment expired."""
    order = await session.get(Order, order_id)
    if order is None:
        return "Order not found"
    if order.status == OrderStatus.PAID:
        return "Already paid, nothing changed"
    update = PaymentUpdate(order.id, PaymentState.CONFIRMED, order.price_usd)
    await apply_payment(session, order.provider, update)
    return f"Credited {order.documents} documents to user {order.user_id}"


async def _settle(order_id: UUID) -> str:
    engine = create_engine(get_settings().database_url)
    try:
        async with create_session_factory(engine)() as session:
            return await settle_order(session, order_id)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.modules.billing.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    settle = commands.add_parser("settle", help="mark an order paid and credit its documents")
    settle.add_argument("order_id", type=UUID)
    args = parser.parse_args()
    sys.stdout.write(asyncio.run(_settle(args.order_id)) + "\n")


if __name__ == "__main__":
    main()
