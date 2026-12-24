from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, cast

from cryptography.fernet import Fernet
from fastapi import Depends, Request
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Local development only, like the other committed dev defaults; production must override it.
DEV_AUTH_SECRET_KEY = "paperwise-local-auth-secret-do-not-use-in-production"
DEV_SECRETS_ENCRYPTION_KEY = "cGFwZXJ3aXNlLWxvY2FsLW9ubHktZW5jcnlwdC1rZXk="
MIN_AUTH_SECRET_LENGTH = 32
GOOGLE_CALLBACK_PATH = "/api/auth/google/callback"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = False
    database_url: str = "postgresql+asyncpg://paperwise:paperwise@localhost:5432/paperwise"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint_url: str = "http://localhost:8333"
    s3_region: str = "us-east-1"
    s3_access_key: str = "paperwise"
    s3_secret_key: SecretStr = SecretStr("paperwise-local-secret")
    s3_bucket: str = "paperwise"
    max_upload_bytes: int = 20 * 1024 * 1024
    deepseek_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-flash"
    llm_thinking: bool = False
    llm_timeout_seconds: float = 120.0
    # USD per million tokens; the cost of a call is not stored unless all three are set.
    llm_price_input_per_mtok: Decimal | None = None
    llm_price_cached_input_per_mtok: Decimal | None = None
    llm_price_output_per_mtok: Decimal | None = None
    # Dispatched outbox rows and consumer receipts older than this are deleted daily.
    outbox_retention_days: int = 14
    extraction_max_pages: int = 20
    # LLM attempts per document, the first run included; a rerun beyond it is refused, because a
    # document that fails after the paid call would otherwise burn money on every rerun.
    extraction_max_attempts: int = 3
    extraction_render_dpi: int = 220
    extraction_supplier_memory: bool = True
    extraction_max_image_side_px: int = 2000
    # Currency code -> largest gross total that may be approved without review, as JSON:
    # {"RUB": 500000, "USD": 5000}. Empty means no limit; other currencies then go to review.
    auto_approve_max_amount: dict[str, Decimal] = {}
    # HS256 key for session tokens; unset outside production falls back to DEV_AUTH_SECRET_KEY.
    auth_secret_key: SecretStr | None = None
    auth_token_ttl_minutes: int = 12 * 60
    # Comma-separated Fernet keys for secrets stored in the DB (mailbox passwords, webhook
    # secrets): the first encrypts, all decrypt (rotation). Unset outside production: a dev key.
    secrets_encryption_key: SecretStr | None = None
    # GlitchTip project DSN (Sentry protocol); unset disables error reporting.
    sentry_dsn: SecretStr | None = None
    # Release reported with errors; production sets it to the deployed image tag.
    sentry_release: str | None = None
    # /api/health/ready fails when the oldest undispatched outbox event is older than this.
    outbox_max_lag_seconds: int = 300
    # Service account key (JSON) for the Google Sheets export target; unset disables it.
    google_service_account_file: Path | None = None
    # Google sign-in for demo users; both unset disable it. The redirect URI defaults to
    # APP_BASE_URL + GOOGLE_CALLBACK_PATH and must be registered in the Google OAuth client.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str | None = None
    # Documents a demo user may upload in total; admins and reviewers are not limited.
    demo_document_quota: int = 20
    # New demo documents accepted per UTC day across all demo users: bounds daily LLM spend.
    demo_daily_document_limit: int = 200
    # Sells document packages; unset disables purchases. "fake" takes no money: development only.
    payment_provider: Literal["fake", "nowpayments"] | None = None
    nowpayments_api_key: SecretStr | None = None
    # Signs the payment webhooks (IPN) sent to APP_BASE_URL + /api/billing/webhook.
    nowpayments_ipn_secret: SecretStr | None = None
    # Test environment with its own keys, no real money.
    nowpayments_sandbox: bool = False
    # Also offers 10 documents for $0.10, to check live payments cheaply; visible to every buyer.
    billing_test_package: bool = False
    # Shown to buyers on the billing page, e.g. for a payment that came short.
    support_email: str | None = None
    # Password login throttling: attempts per client IP and failed attempts per email are counted
    # in a fixed window; over either limit the login gets 429 before the password is checked.
    login_window_seconds: int = 15 * 60
    login_max_attempts_per_ip: int = 30
    login_max_failures_per_email: int = 10
    # Lets webhook targets point to localhost and private networks; local development only.
    webhook_allow_private_networks: bool = False
    # Telegram bot (intake and notifications); both unset disable it.
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str | None = None
    # Public URL of the web app, used in links sent outside it (Telegram messages). Telegram drops
    # links to "localhost", but keeps "*.localhost", which browsers resolve to this machine.
    app_base_url: str = "http://paperwise.localhost:5173"

    @field_validator(
        "secrets_encryption_key",
        "sentry_dsn",
        "sentry_release",
        "google_service_account_file",
        "google_client_id",
        "google_client_secret",
        "google_redirect_uri",
        "telegram_bot_token",
        "telegram_bot_username",
        "payment_provider",
        "nowpayments_api_key",
        "nowpayments_ipn_secret",
        "support_email",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("telegram_bot_username")
    @classmethod
    def _strip_at_sign(cls, value: str | None) -> str | None:
        return value.strip().removeprefix("@") or None if value is not None else None

    @model_validator(mode="after")
    def _require_auth_secret_in_production(self) -> Settings:
        key = self.auth_secret_key.get_secret_value() if self.auth_secret_key else ""
        if self.app_env == "production" and len(key) < MIN_AUTH_SECRET_LENGTH:
            raise ValueError(f"AUTH_SECRET_KEY must be at least {MIN_AUTH_SECRET_LENGTH} chars")
        return self

    @model_validator(mode="after")
    def _forbid_fake_payments_in_production(self) -> Settings:
        if self.app_env == "production" and self.payment_provider == "fake":
            raise ValueError("PAYMENT_PROVIDER=fake is not allowed in production")
        if self.app_env == "production" and self.nowpayments_sandbox:
            raise ValueError("NOWPAYMENTS_SANDBOX is not allowed in production")
        return self

    @model_validator(mode="after")
    def _require_nowpayments_keys(self) -> Settings:
        if self.payment_provider == "nowpayments" and not (
            self.nowpayments_api_key and self.nowpayments_ipn_secret
        ):
            raise ValueError("NOWPAYMENTS_API_KEY and NOWPAYMENTS_IPN_SECRET are required")
        return self

    @model_validator(mode="after")
    def _check_secrets_encryption_key(self) -> Settings:
        if self.secrets_encryption_key is None:
            if self.app_env == "production":
                raise ValueError("SECRETS_ENCRYPTION_KEY is required in production")
            return self
        try:
            for key in self.secrets_encryption_keys:
                Fernet(key)
        except ValueError as error:
            raise ValueError(
                "SECRETS_ENCRYPTION_KEY must be Fernet keys, comma-separated"
            ) from error
        return self

    @property
    def secrets_encryption_keys(self) -> list[str]:
        if self.secrets_encryption_key is None:
            return [DEV_SECRETS_ENCRYPTION_KEY]
        raw = self.secrets_encryption_key.get_secret_value()
        return [key.strip() for key in raw.split(",") if key.strip()] or [""]

    @property
    def telegram_enabled(self) -> bool:
        return self.telegram_bot_token is not None and self.telegram_bot_username is not None

    @property
    def google_callback_url(self) -> str:
        return self.google_redirect_uri or self.app_base_url.rstrip("/") + GOOGLE_CALLBACK_PATH

    @property
    def auth_secret(self) -> str:
        key = self.auth_secret_key.get_secret_value() if self.auth_secret_key else ""
        return key or DEV_AUTH_SECRET_KEY


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
