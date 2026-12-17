from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain import Role, normalize_email
from app.modules.identity.models import User
from app.modules.identity.passwords import MIN_PASSWORD_LENGTH, hash_password


class UserError(Exception):
    pass


async def create_user(session: AsyncSession, email: str, password: str, role: Role) -> User:
    email = normalize_email(email)
    if "@" not in email:
        raise UserError(f"Not an email address: {email!r}")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UserError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if await session.scalar(select(User.id).where(User.email == email)):
        raise UserError(f"User {email} already exists")
    user = User(email=email, password_hash=await hash_password(password), role=role)
    session.add(user)
    await session.flush()
    return user


async def set_password(session: AsyncSession, email: str, password: str) -> User:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UserError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    user = await session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise UserError(f"User {email} not found")
    user.password_hash = await hash_password(password)
    user.session_version += 1
    await session.flush()
    return user
