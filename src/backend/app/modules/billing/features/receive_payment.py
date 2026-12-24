from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.dependencies import PaymentProviderDep
from app.modules.billing.domain import EntryReason, OrderStatus, next_status
from app.modules.billing.models import Balance, LedgerEntry, Order
from app.shared.db import SessionDep
from app.shared.payments import InvalidWebhookError, PaymentUpdate

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["billing"])


class UnknownOrderError(Exception):
    pass


async def apply_payment(session: AsyncSession, provider: str, update: PaymentUpdate) -> None:
    # The row lock serializes repeated webhooks of one order, so it is credited once.
    order = await session.scalar(
        select(Order)
        .where(Order.id == update.order_id, Order.provider == provider)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise UnknownOrderError
    previous = OrderStatus(order.status)
    order.status = next_status(
        previous, update.state, paid_usd=update.paid_usd, price_usd=order.price_usd
    )
    order.paid_usd = max(order.paid_usd, update.paid_usd)
    if order.status == OrderStatus.PAID and previous != OrderStatus.PAID:
        order.paid_at = datetime.now(UTC)
        await _credit(session, order)
    await session.commit()
    logger.info("payment_update", order_id=str(order.id), state=update.state, status=order.status)


async def _credit(session: AsyncSession, order: Order) -> None:
    session.add(
        LedgerEntry(
            user_id=order.user_id,
            documents=order.documents,
            reason=EntryReason.PURCHASE,
            order_id=order.id,
        )
    )
    statement = insert(Balance).values(user_id=order.user_id, documents=order.documents)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[Balance.user_id],
            set_={"documents": Balance.documents + order.documents},
        )
    )


@router.post(
    "/billing/webhook",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Not signed by the payment provider"},
        status.HTTP_404_NOT_FOUND: {"description": "Unknown order or purchases not configured"},
    },
)
async def receive_payment(
    request: Request, session: SessionDep, provider: PaymentProviderDep
) -> None:
    """Called by the payment provider; authenticated by the signature, not by a session."""
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "purchases_disabled")
    try:
        update = provider.parse_webhook(await request.body(), request.headers)
    except InvalidWebhookError:
        logger.warning("payment_webhook_rejected")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid webhook") from None
    try:
        await apply_payment(session, provider.name, update)
    except UnknownOrderError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown order") from None
