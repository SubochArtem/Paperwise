from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.billing.dependencies import PaymentProviderDep
from app.modules.billing.domain import available_packages
from app.shared.config import SettingsDep

router = APIRouter(tags=["billing"])


class PackageOut(BaseModel):
    code: str
    price_usd: Decimal
    documents: int


class PackageList(BaseModel):
    items: list[PackageOut]
    # False while no payment provider is configured.
    purchases_enabled: bool
    # Whom to write to about a payment.
    support_email: str | None


@router.get("/billing/packages")
async def list_packages(provider: PaymentProviderDep, settings: SettingsDep) -> PackageList:
    return PackageList(
        items=[
            PackageOut(code=p.code, price_usd=p.price_usd, documents=p.documents)
            for p in available_packages(with_test=settings.billing_test_package)
        ],
        purchases_enabled=provider is not None,
        support_email=settings.support_email,
    )
