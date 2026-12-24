import re
from uuid import uuid7

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.shared.config import Settings

PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/health/ready"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
    ("GET", "/api/auth/options"),
    ("GET", "/api/auth/google/login"),
    # Authenticated by the payment provider's signature.
    ("POST", "/api/billing/webhook"),
}
# Excluded from OpenAPI, so not discovered from the schema.
HIDDEN = {("GET", "/api/documents/stream")}


async def test_every_api_route_except_public_ones_requires_a_session() -> None:
    app = create_app(Settings(app_env="test"))
    operations = {
        (method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item
    } | HIDDEN
    assert operations >= PUBLIC

    unauthorized = set()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for method, path in operations - PUBLIC:
            url = re.sub(r"\{[^}]+\}", str(uuid7()), path)
            response = await client.request(method, url)
            if response.status_code == 401:
                unauthorized.add((method, path))

    assert unauthorized == operations - PUBLIC


def test_production_requires_auth_secret() -> None:
    with pytest.raises(ValueError, match="AUTH_SECRET_KEY"):
        Settings(app_env="production", secrets_encryption_key=Fernet.generate_key().decode())
    with pytest.raises(ValueError, match="AUTH_SECRET_KEY"):
        Settings(
            app_env="production",
            auth_secret_key="short",
            secrets_encryption_key=Fernet.generate_key().decode(),
        )
    settings = Settings(
        app_env="production",
        auth_secret_key="k" * 32,
        secrets_encryption_key=Fernet.generate_key().decode(),
    )
    assert settings.auth_secret == "k" * 32


def test_production_refuses_fake_payments() -> None:
    with pytest.raises(ValueError, match="PAYMENT_PROVIDER"):
        Settings(
            app_env="production",
            auth_secret_key="k" * 32,
            secrets_encryption_key=Fernet.generate_key().decode(),
            payment_provider="fake",
        )


def test_nowpayments_needs_its_keys_and_real_money_in_production() -> None:
    with pytest.raises(ValueError, match="NOWPAYMENTS_IPN_SECRET"):
        Settings(app_env="test", payment_provider="nowpayments", nowpayments_api_key="key")
    with pytest.raises(ValueError, match="NOWPAYMENTS_SANDBOX"):
        Settings(
            app_env="production",
            auth_secret_key="k" * 32,
            secrets_encryption_key=Fernet.generate_key().decode(),
            payment_provider="nowpayments",
            nowpayments_api_key="key",
            nowpayments_ipn_secret="secret",
            nowpayments_sandbox=True,
        )
