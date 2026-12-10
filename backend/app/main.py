import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import sentry_sdk
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import settings
from app.core import storage
from app.core.database import CommitBeforeResponse, async_session_factory, engine
from app.core.llm_usage import LLMUsageContextMiddleware
from app.services import call_scheduler, export_service, lender_service
from app.services.category_service import seed_default_categories

logger = logging.getLogger(__name__)


def _init_sentry() -> None:
    """Initialise Sentry crash + performance monitoring.

    Called at import time so the FastAPI / Starlette / SQLAlchemy / httpx
    integrations auto-install before any code that needs them runs.

    Two independent gates keep dev errors out of production projects:
      1. Empty `sentry_dsn` (the default) → no-op.
      2. `sentry_environment == "development"` → no-op even if a DSN
         is mistakenly present. This protects against someone copying
         `.env.production` to local for testing.

    PII intentionally off: this is a finance app and the default `pii`
    behaviour sends user IPs + emails. We attach the JWT user_id via the
    auth dependency separately when we want richer context.
    """
    if not settings.sentry_dsn:
        return
    if settings.sentry_environment == "development":
        logger.info("sentry_dsn is set but sentry_environment=development; skipping init")
        return
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        send_default_pii=False,
        # Auto-detect integrations (fastapi, starlette, asyncio,
        # sqlalchemy, httpx) — the [fastapi] sentry-sdk extra ships
        # everything needed to instrument them.
    )


_init_sentry()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    async with async_session_factory() as session:
        await seed_default_categories(session)
        await session.commit()
    try:
        await storage.ensure_bucket()
    except Exception as exc:  # noqa: BLE001 - non-fatal at boot
        logger.warning("storage.ensure_bucket failed at startup: %s", exc)
    export_service.warm_pdf_renderer()
    scheduler: asyncio.Task[None] | None = None
    if call_scheduler.should_run():
        scheduler = asyncio.create_task(call_scheduler.scheduler_loop())
    # The lender demo's synthetic branch, regenerated ahead of visitors.
    demo_warm: asyncio.Task[None] | None = None
    if settings.demo_enabled and settings.lender_demo_enabled:
        demo_warm = asyncio.create_task(lender_service.demo_warm_loop())
    yield
    # Shutdown
    for task in (scheduler, demo_warm):
        if task is not None:
            task.cancel()
    export_service.stop_pdf_renderer()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Fivo API",
        description="Voice-first financial management backend",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # The web app is on another domain, so the browser asks permission
        # (a preflight) before each new API URL. Two hours is the most
        # Chrome will remember an answer for; Starlette's default is 10 min.
        max_age=7200,
    )

    app.add_middleware(LLMUsageContextMiddleware)
    app.add_middleware(CommitBeforeResponse)

    app.include_router(api_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.1.0"}

    return app


app = create_app()
