from typing import Annotated, cast

from fastapi import Depends, Request

from app.modules.identity.public import CurrentUser, CurrentUserDep
from app.modules.review.ports import CounterpartyAccess


async def current_reviewer(user: CurrentUserDep) -> CurrentUser:
    return user


def get_counterparty_access(request: Request) -> CounterpartyAccess:
    return cast(CounterpartyAccess, request.app.state.counterparty_access)


ReviewerDep = Annotated[CurrentUser, Depends(current_reviewer)]
CounterpartyAccessDep = Annotated[CounterpartyAccess, Depends(get_counterparty_access)]
