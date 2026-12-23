from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.ai.providers import close_http_client
from app.api.router import api_v1_router
from app.core.config import get_settings
from app.core.database import close_db_pool, warmup_db_pool
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Application factory for the Agri AI Knowledge Engine backend."""
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        warmup_db_pool(settings)
        try:
            yield
        finally:
            await close_http_client()
            close_db_pool()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend API for the Agri AI Knowledge Engine — an independent "
            "Agricultural Knowledge Management and Processing System."
        ),
        docs_url="/docs" if settings.debug or settings.app_env == "development" else None,
        redoc_url="/redoc" if settings.debug or settings.app_env == "development" else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(
            dict.fromkeys(
                [
                    *settings.cors_origins_list,
                    "https://agri-ai-knowledge-engine.vercel.app",
                ]
            )
        ),
        allow_origin_regex=r"^https://agri-ai-knowledge-engine(?:-[a-z0-9-]+)?\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        start_time = time.perf_counter()

        response = await call_next(request)
        duration_ms = (time.perf_counter() - start_time) * 1000
        response.headers["X-Request-ID"] = request_id

        logger.info(
            "%s %s -> %s (%.1f ms) [req=%s]",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            request_id,
        )
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "health": f"{settings.api_v1_prefix}/health",
            "test_connection": f"{settings.api_v1_prefix}/system/test-connection",
        }

    logger.info(
        "Initialized %s v%s (env=%s, cors_origins=%s)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
        settings.cors_origins_list,
    )
    return app


app = create_app()
