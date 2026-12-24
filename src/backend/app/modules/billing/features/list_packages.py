from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.billing.dependencies import PaymentProviderDep
from app.modules.billing.domain import PACKAGES

router = APIRouter(tags=["billing"])


class PackageOut(BaseModel):
    code: str
    price_usd: Decimal
    documents: int


class PackageList(BaseModel):
    items: list[PackageOut]
    # False while no payment provider is configured.
    purchases_enabled: bool


@router.get("/billing/packages")
async def list_packages(provider: PaymentProviderDep) -> PackageList:
    return PackageList(
        items=[
            PackageOut(code=p.code, price_usd=p.price_usd, documents=p.documents) for p in PACKAGES
        ],
        purchases_enabled=provider is not None,
    )
