from urllib.parse import urlencode

from app.shared.google_sign_in import GoogleIdentity, GoogleSignInError


class FakeGoogleSignIn:
    def __init__(self) -> None:
        self.identities: dict[str, GoogleIdentity] = {}
        self.redirect_uris: list[str] = []

    def authorization_url(self, *, state: str, redirect_uri: str) -> str:
        return "https://google.test/auth?" + urlencode(
            {"state": state, "redirect_uri": redirect_uri}
        )

    async def exchange_code(self, *, code: str, redirect_uri: str) -> GoogleIdentity:
        self.redirect_uris.append(redirect_uri)
        if code not in self.identities:
            raise GoogleSignInError("unknown code")
        return self.identities[code]


class FakeRateLimiter:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    async def hit(self, key: str, window_seconds: int) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def count(self, key: str) -> int:
        return self.counts.get(key, 0)

    async def reset(self, key: str) -> None:
        self.counts.pop(key, None)
