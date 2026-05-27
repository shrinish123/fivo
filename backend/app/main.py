from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import logging

from app.api.router import api_router
from app.config import settings
from app.core import storage
from app.core.database import async_session_factory, engine
from app.services.category_service import seed_default_categories

logger = logging.getLogger(__name__)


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
    yield
    # Shutdown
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
    )

    app.include_router(api_router)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "version": "0.1.0"}

    return app


app = create_app()
