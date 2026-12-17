from datetime import UTC, datetime, timedelta
from uuid import uuid7

import jwt

from app.modules.identity.domain import (
    SessionToken,
    TokenSettings,
    issue_token,
    normalize_email,
    read_token,
    safe_redirect,
)

SETTINGS = TokenSettings(secret="s" * 32, ttl=timedelta(hours=1))


def test_token_round_trip() -> None:
    token = SessionToken(uuid7(), 3)
    assert read_token(issue_token(token, SETTINGS), SETTINGS) == token


def test_expired_token_is_rejected() -> None:
    token = issue_token(
        SessionToken(uuid7(), 0), SETTINGS, now=datetime.now(UTC) - timedelta(hours=2)
    )
    assert read_token(token, SETTINGS) is None


def test_token_signed_with_another_secret_is_rejected() -> None:
    other = TokenSettings(secret="o" * 32, ttl=SETTINGS.ttl)
    assert read_token(issue_token(SessionToken(uuid7(), 0), other), SETTINGS) is None


def test_malformed_tokens_are_rejected() -> None:
    assert read_token("not-a-token", SETTINGS) is None
    no_exp = jwt.encode({"sub": str(uuid7())}, SETTINGS.secret, algorithm="HS256")
    assert read_token(no_exp, SETTINGS) is None
    bad_sub = jwt.encode(
        {"sub": "42", "exp": datetime.now(UTC) + timedelta(hours=1)},
        SETTINGS.secret,
        algorithm="HS256",
    )
    assert read_token(bad_sub, SETTINGS) is None
    unsigned = jwt.encode({"sub": str(uuid7())}, key="", algorithm="none")
    assert read_token(unsigned, SETTINGS) is None


def test_normalize_email() -> None:
    assert normalize_email("  Anna@Example.COM ") == "anna@example.com"


def test_safe_redirect_keeps_only_same_origin_paths() -> None:
    assert safe_redirect("/review?status=pending") == "/review?status=pending"
    for target in (None, "", "https://evil.example", "//evil.example", "/\\evil.example", "x"):
        assert safe_redirect(target) == "/"


def test_token_without_integer_version_is_rejected() -> None:
    exp = datetime.now(UTC) + timedelta(hours=1)
    for claims in (
        {"sub": str(uuid7()), "exp": exp},
        {"sub": str(uuid7()), "ver": "0", "exp": exp},
    ):
        assert read_token(jwt.encode(claims, SETTINGS.secret, algorithm="HS256"), SETTINGS) is None
