from fastapi import APIRouter

from app.modules.billing.features import (
    create_order,
    get_quota,
    list_orders,
    list_packages,
    receive_payment,
)

router = APIRouter()
router.include_router(get_quota.router)
router.include_router(list_packages.router)
router.include_router(list_orders.router)
router.include_router(create_order.router)

# Mounted without the login requirement.
webhook_router = receive_payment.router
