from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.modules.billing.models import Order
from app.modules.billing.schemas import OrderOut
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep

router = APIRouter(tags=["billing"])


class OrderList(BaseModel):
    items: list[OrderOut]
    total: int


@router.get("/billing/orders")
async def list_orders(
    session: SessionDep,
    user: CurrentUserDep,
    *,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderList:
    """The caller's own orders, newest first."""
    query = select(Order).where(Order.user_id == user.id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    orders = await session.scalars(
        query.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).offset(offset)
    )
    return OrderList(items=[OrderOut.from_model(order) for order in orders], total=total or 0)
