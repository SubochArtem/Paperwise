from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute

from app.counterparty_access import RegistryCounterpartyAccess
from app.infrastructure.fake_payments import FakePaymentProvider
from app.infrastructure.google_sheets import open_google_sheets_client
from app.infrastructure.google_sign_in import open_google_sign_in
from app.infrastructure.nowpayments import open_nowpayments
from app.infrastructure.redis_rate_limiter import open_redis_rate_limiter
from app.infrastructure.s3 import open_s3_storage
from app.modules.analytics.router import router as analytics_router
from app.modules.billing.router import router as billing_router
from app.modules.billing.router import webhook_router as billing_webhook_router
from app.modules.contracts.router import router as contracts_router
from app.modules.counterparties.router import router as counterparties_router
from app.modules.documents.notifications import STATUS_CHANNEL
from app.modules.documents.ports import FileStorage
from app.modules.documents.router import router as documents_router
from app.modules.evals.router import router as evals_router
from app.modules.export.router import router as export_router
from app.modules.extraction.router import router as extraction_router
from app.modules.identity.public import current_user
from app.modules.identity.router import router as identity_router
from app.modules.notifications.router import router as notifications_router
from app.modules.review.router import router as review_router
from app.modules.validation.router import router as validation_router
from app.shared import health
from app.shared.config import Settings, get_settings
from app.shared.db import create_engine, create_session_factory
from app.shared.logging import configure_logging
from app.shared.monitoring import init_error_tracking
from app.shared.pg_notify import PgListener


def create_app(
    settings: Settings | None = None, file_storage: FileStorage | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    init_error_tracking(settings, "api")
    engine = create_engine(settings.database_url)
    pg_listener = PgListener(settings.database_url, [STATUS_CHANNEL])

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if file_storage is None:
                app.state.file_storage = await stack.enter_async_context(open_s3_storage(settings))
            app.state.rate_limiter = await stack.enter_async_context(
                open_redis_rate_limiter(settings.redis_url)
            )
            if settings.google_client_id and settings.google_client_secret:
                app.state.google_sign_in = await stack.enter_async_context(
                    open_google_sign_in(
                        settings.google_client_id,
                        settings.google_client_secret.get_secret_value(),
                    )
                )
            if settings.google_service_account_file is not None:
                app.state.sheets_client = await stack.enter_async_context(
                    open_google_sheets_client(settings.google_service_account_file)
                )
            if (
                settings.payment_provider == "nowpayments"
                and settings.nowpayments_api_key
                and settings.nowpayments_ipn_secret
            ):
                app.state.payment_provider = await stack.enter_async_context(
                    open_nowpayments(
                        api_key=settings.nowpayments_api_key.get_secret_value(),
                        ipn_secret=settings.nowpayments_ipn_secret.get_secret_value(),
                        app_base_url=settings.app_base_url,
                        sandbox=settings.nowpayments_sandbox,
                    )
                )
            await pg_listener.start()
            stack.push_async_callback(pg_listener.stop)
            yield
            await engine.dispose()

    app = FastAPI(
        title="Paperwise",
        version="0.1.0",
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        # Under /api, so the reverse proxy serves them to API key users.
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.session_factory = create_session_factory(engine)
    app.state.file_storage = file_storage
    app.state.pg_listener = pg_listener
    app.state.google_sign_in = None
    app.state.sheets_client = None
    app.state.payment_provider = (
        FakePaymentProvider() if settings.payment_provider == "fake" else None
    )
    app.state.counterparty_access = RegistryCounterpartyAccess()

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(identity_router)
    api.include_router(billing_webhook_router)
    protected = APIRouter(
        dependencies=[Depends(current_user)],
        responses={401: {"description": "Not authenticated"}},
    )
    protected.include_router(documents_router)
    protected.include_router(extraction_router)
    protected.include_router(validation_router)
    protected.include_router(review_router)
    protected.include_router(counterparties_router)
    protected.include_router(contracts_router)
    protected.include_router(export_router)
    protected.include_router(notifications_router)
    protected.include_router(evals_router)
    protected.include_router(analytics_router)
    protected.include_router(billing_router)
    api.include_router(protected)
    app.include_router(api)
    return app


# Operation ids become function names in the generated frontend client.
def _operation_id(route: APIRoute) -> str:
    return route.name


app = create_app()
