from typing import Protocol

from app.shared.google_sign_in import GoogleIdentity


class GoogleSignIn(Protocol):
    def authorization_url(self, *, state: str, redirect_uri: str) -> str: ...

    async def exchange_code(self, *, code: str, redirect_uri: str) -> GoogleIdentity:
        """Raises GoogleSignInError when the code or the returned ID token is not valid."""
        ...


class RateLimiter(Protocol):
    async def hit(self, key: str, window_seconds: int) -> int:
        """Counts one event in the key's fixed window (started by its first event); returns the
        window's count so far."""
        ...

    async def count(self, key: str) -> int: ...

    async def reset(self, key: str) -> None: ...
