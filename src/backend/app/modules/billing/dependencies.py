from typing import Annotated, cast

from fastapi import Depends, Request

from app.modules.billing.ports import PaymentProvider


def get_payment_provider(request: Request) -> PaymentProvider | None:
    return cast(PaymentProvider | None, getattr(request.app.state, "payment_provider", None))


PaymentProviderDep = Annotated[PaymentProvider | None, Depends(get_payment_provider)]
