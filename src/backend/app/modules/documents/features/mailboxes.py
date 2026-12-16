from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError

from app.modules.documents.models import Mailbox
from app.modules.identity.public import (
    BROWSER_ONLY,
    CurrentUser,
    CurrentUserDep,
    SessionCurrentUserDep,
    owner_scope,
)
from app.shared.db import SessionDep
from app.shared.network import is_private_host

router = APIRouter(tags=["mailboxes"])

MAILBOX_EXISTS = "mailbox_exists"
MAILBOX_HOST_NOT_PUBLIC = "mailbox_host_not_public"
MAILBOX_PORT_NOT_ALLOWED = "mailbox_port_not_allowed"
# Demo users reach only standard IMAP ports, so the poller cannot be used to probe other services.
DEMO_PORTS = frozenset({143, 993})

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Host = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Folder = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Password = Annotated[str, StringConstraints(max_length=500)]


class MailboxIn(BaseModel):
    name: Name
    host: Host
    port: Annotated[int, Field(ge=1, le=65535)] = 993
    use_ssl: bool = True
    username: Username
    # Write-only. Required on create; omitted on update: keep the stored password.
    password: Password | None = None
    folder: Folder = "INBOX"
    enabled: bool = True


class MailboxOut(BaseModel):
    id: UUID
    name: str
    host: str
    port: int
    use_ssl: bool
    username: str
    folder: str
    enabled: bool
    last_polled_at: datetime | None
    last_error: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, mailbox: Mailbox) -> Self:
        return cls(
            id=mailbox.id,
            name=mailbox.name,
            host=mailbox.host,
            port=mailbox.port,
            use_ssl=mailbox.use_ssl,
            username=mailbox.username,
            folder=mailbox.folder,
            enabled=mailbox.enabled,
            last_polled_at=mailbox.last_polled_at,
            last_error=mailbox.last_error,
            created_at=mailbox.created_at,
        )


def _owned_by(user: CurrentUser) -> ColumnElement[bool]:
    return Mailbox.owner_id.is_not_distinct_from(owner_scope(user))


async def _get_or_404(session: SessionDep, user: CurrentUser, mailbox_id: UUID) -> Mailbox:
    mailbox = await session.scalar(select(Mailbox).where(Mailbox.id == mailbox_id, _owned_by(user)))
    if mailbox is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mailbox not found")
    return mailbox


def _ensure_allowed_server(body: MailboxIn, user: CurrentUser) -> None:
    """Demo users' mailboxes must be on public IMAP servers; the poller checks the resolved
    address again before connecting."""
    if owner_scope(user) is None:
        return
    if is_private_host(body.host):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, MAILBOX_HOST_NOT_PUBLIC)
    if body.port not in DEMO_PORTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, MAILBOX_PORT_NOT_ALLOWED)


@router.get("/mailboxes")
async def list_mailboxes(session: SessionDep, user: CurrentUserDep) -> list[MailboxOut]:
    """The organization's mailboxes for staff, the user's own mailbox for a demo user."""
    mailboxes = await session.scalars(
        select(Mailbox).where(_owned_by(user)).order_by(func.lower(Mailbox.name), Mailbox.id)
    )
    return [MailboxOut.from_model(mailbox) for mailbox in mailboxes]


@router.post(
    "/mailboxes",
    status_code=status.HTTP_201_CREATED,
    responses={
        **BROWSER_ONLY,
        status.HTTP_409_CONFLICT: {"description": "A demo user already has a mailbox"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Password is required, or the server is not allowed for demo users"
        },
    },
)
async def create_mailbox(
    body: MailboxIn, session: SessionDep, user: SessionCurrentUserDep
) -> MailboxOut:
    if not body.password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Password is required")
    _ensure_allowed_server(body, user)
    mailbox = Mailbox(
        **body.model_dump(exclude={"password"}),
        password=body.password,
        owner_id=owner_scope(user),
    )
    session.add(mailbox)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, MAILBOX_EXISTS) from None
    await session.refresh(mailbox)
    return MailboxOut.from_model(mailbox)


@router.put(
    "/mailboxes/{mailbox_id:uuid}",
    responses={
        **BROWSER_ONLY,
        status.HTTP_404_NOT_FOUND: {"description": "Mailbox not found"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "The server is not allowed for demo users"
        },
    },
)
async def update_mailbox(
    mailbox_id: UUID, body: MailboxIn, session: SessionDep, user: SessionCurrentUserDep
) -> MailboxOut:
    mailbox = await _get_or_404(session, user, mailbox_id)
    _ensure_allowed_server(body, user)
    position_changed = (mailbox.host, mailbox.username, mailbox.folder) != (
        body.host,
        body.username,
        body.folder,
    )
    for field, value in body.model_dump(exclude={"password"}).items():
        setattr(mailbox, field, value)
    if body.password:
        mailbox.password = body.password
    if position_changed:
        mailbox.last_uid = None
        mailbox.uid_validity = None
    mailbox.last_error = None
    await session.commit()
    await session.refresh(mailbox)
    return MailboxOut.from_model(mailbox)


@router.delete(
    "/mailboxes/{mailbox_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_404_NOT_FOUND: {"description": "Mailbox not found"}},
)
async def delete_mailbox(mailbox_id: UUID, session: SessionDep, user: CurrentUserDep) -> Response:
    mailbox = await _get_or_404(session, user, mailbox_id)
    await session.delete(mailbox)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
