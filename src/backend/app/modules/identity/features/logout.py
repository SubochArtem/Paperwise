from typing import Annotated

from fastapi import APIRouter, Cookie, Response, status

from app.modules.identity.dependencies import SESSION_COOKIE, find_session_user
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["identity"])


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> None:
    """Signs the user out on every device: a copied cookie must not outlive the logout."""
    user = await find_session_user(session, settings, token)
    if user is not None:
        user.session_version += 1
        await session.commit()
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api",
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )
