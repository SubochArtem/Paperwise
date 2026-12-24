from datetime import timedelta

import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app.modules.billing.dependencies import PaymentProviderDep
from app.modules.billing.domain import MAX_ORDERS_PER_HOUR, OrderStatus, find_package
from app.modules.billing.models import Order
from app.modules.billing.schemas import OrderOut
from app.modules.identity.public import BROWSER_ONLY, SessionCurrentUserDep, sees_all_data
from app.shared.config import SettingsDep
from app.shared.db import SessionDep
from app.shared.payments import InvoiceRequest, PaymentProviderError

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["billing"])


class CreateOrderRequest(BaseModel):
    package: str


@router.post(
    "/billing/orders",
    status_code=status.HTTP_201_CREATED,
    responses={
        **BROWSER_ONLY,
        status.HTTP_404_NOT_FOUND: {"description": "Unknown package"},
        status.HTTP_409_CONFLICT: {"description": "The account has no document limit"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Too many orders in the last hour"},
        status.HTTP_502_BAD_GATEWAY: {"description": "The payment provider failed"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Purchases are not configured"},
    },
)
async def create_order(
    body: CreateOrderRequest,
    session: SessionDep,
    user: SessionCurrentUserDep,
    provider: PaymentProviderDep,
    settings: SettingsDep,
) -> OrderOut:
    if provider is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "purchases_disabled")
    if sees_all_data(user):
        raise HTTPException(status.HTTP_409_CONFLICT, "unlimited_account")
    package = find_package(body.package, with_test=settings.billing_test_package)
    if package is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown package")
    recent = await session.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.user_id == user.id, Order.created_at > func.now() - timedelta(hours=1))
    )
    if (recent or 0) >= MAX_ORDERS_PER_HOUR:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_orders")

    order = Order(
        user_id=user.id,
        package=package.code,
        price_usd=package.price_usd,
        documents=package.documents,
        provider=provider.name,
    )
    session.add(order)
    # Committed before the invoice exists, so a webhook always finds its order.
    await session.commit()
    try:
        invoice = await provider.create_invoice(
            InvoiceRequest(
                order_id=order.id,
                amount_usd=order.price_usd,
                description=f"Paperwise: {order.documents} documents",
            )
        )
    except PaymentProviderError:
        logger.exception("invoice_creation_failed", order_id=str(order.id))
        order.status = OrderStatus.FAILED
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "payment_provider_failed") from None
    order.provider_invoice_id = invoice.provider_invoice_id
    order.payment_url = invoice.payment_url
    await session.commit()
    await session.refresh(order)
    logger.info("order_created", order_id=str(order.id), package=order.package)
    return OrderOut.from_model(order)
