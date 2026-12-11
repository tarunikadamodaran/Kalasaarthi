"""FastAPI application factory and lifespan management."""

import mimetypes
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter, Histogram

from app.core.config import Settings, get_settings
from app.core.db import create_engine_and_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.core.redis import create_redis_client
from app.core.telemetry import configure_telemetry
from app.modules.admin.router import router as admin_router
from app.modules.ai.router import router as ai_router
from app.modules.auth.router import router as auth_router
from app.modules.health.router import router as health_router
from app.modules.listings.router import router as listings_router
from app.modules.listings.ssr_router import _FRONTEND_DIST
from app.modules.listings.ssr_router import router as ssr_router
from app.modules.media.router import router as media_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.realtime.router import router as realtime_router
from app.modules.search.router import router as search_router
from app.modules.sellers.router import router as sellers_router
from app.modules.users.router import router as users_router

HTTP_REQUESTS_TOTAL = Counter(
    "kalasaarthi_http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status_code"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "kalasaarthi_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize and cleanly tear down database and Redis clients."""
    settings: Settings = app.state.settings
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    redis_client = create_redis_client(settings.redis_url)

    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.redis = redis_client

    logger.info("application_started", env=settings.app_env)
    try:
        yield
    finally:
        await redis_client.aclose()
        await engine.dispose()
        logger.info("application_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    mimetypes.add_type("font/woff2", ".woff2")
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=route_path,
            status_code=str(response.status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            path=route_path,
        ).observe(duration)
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), camera=(self), microphone=(self)"
        )
        if resolved_settings.app_env == "production" or resolved_settings.cookie_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    configure_telemetry(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(sellers_router)
    app.include_router(admin_router)
    app.include_router(media_router)
    app.include_router(listings_router)
    app.include_router(ai_router)
    app.include_router(realtime_router)
    app.include_router(search_router)
    app.include_router(orders_router)
    app.include_router(payments_router)
    # Mount static SPA assets/fonts BEFORE the catch-all `/app/{spa_path:path}` route
    if (_FRONTEND_DIST / "assets").exists():
        app.mount(
            "/app/assets",
            StaticFiles(directory=str(_FRONTEND_DIST / "assets")),
            name="spa-assets",
        )
    if (_FRONTEND_DIST / "fonts").exists():
        app.mount(
            "/app/fonts",
            StaticFiles(directory=str(_FRONTEND_DIST / "fonts")),
            name="spa-fonts",
        )
    app.include_router(ssr_router)
    return app


app = create_app()
