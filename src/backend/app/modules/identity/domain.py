import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID

import jwt

TOKEN_ALGORITHM = "HS256"
API_KEY_PREFIX = "pw_"
MAX_API_KEYS_PER_USER = 10


class Role(StrEnum):
    ADMIN = "admin"
    REVIEWER = "reviewer"
    DEMO = "demo"


def has_document_quota(role: Role) -> bool:
    return role == Role.DEMO


def safe_redirect(target: str | None) -> str:
    """Only same-origin paths, so a crafted redirect cannot send the user to another site."""
    if target and target.startswith("/") and not target.startswith(("//", "/\\")):
        return target
    return "/"


def normalize_email(email: str) -> str:
    return email.strip().lower()


@dataclass(frozen=True)
class TokenSettings:
    secret: str
    ttl: timedelta


@dataclass(frozen=True)
class SessionToken:
    user_id: UUID
    # Must equal users.session_version: bumping it revokes every token issued before.
    version: int


def issue_token(token: SessionToken, settings: TokenSettings, now: datetime | None = None) -> str:
    issued_at = now or datetime.now(UTC)
    claims = {
        "sub": str(token.user_id),
        "ver": token.version,
        "iat": issued_at,
        "exp": issued_at + settings.ttl,
    }
    return jwt.encode(claims, settings.secret, algorithm=TOKEN_ALGORITHM)


def read_token(token: str, settings: TokenSettings) -> SessionToken | None:
    try:
        claims = jwt.decode(
            token,
            settings.secret,
            algorithms=[TOKEN_ALGORITHM],
            options={"require": ["sub", "ver", "exp"]},
        )
        version = claims["ver"]
        if type(version) is not int:
            return None
        return SessionToken(UUID(claims["sub"]), version)
    except jwt.InvalidTokenError, ValueError:
        return None


def generate_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def is_api_key(token: str) -> bool:
    return token.startswith(API_KEY_PREFIX)


def hash_api_key(key: str) -> str:
    # The key is 256 random bits, so a fast unsalted hash is enough to make a leaked table useless.
    return hashlib.sha256(key.encode()).hexdigest()


def api_key_hint(key: str) -> str:
    return key[: len(API_KEY_PREFIX) + 4]
