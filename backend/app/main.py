"""FastAPI application factory and HTTP lifecycle setup."""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.rate_limit import PostgresFixedWindowRateLimiter
from app.db.session import get_engine
from app.modules.auth.dev_local_oidc import create_dev_oidc_router

logger = logging.getLogger(__name__)


def _extract_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP without trusting forwarded headers from untrusted peers."""
    peer_ip = request.client.host if request.client else "unknown"
    trusted = settings.trusted_proxy_ip_set
    if trusted and peer_ip in trusted:
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        if forwarded_for:
            hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
            for hop in reversed(hops):
                if hop not in trusted:
                    return hop
            if hops:
                return hops[0]
    return peer_ip


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and graceful shutdown of shared resources."""
    settings: Settings = app.state.settings
    logger.info(
        "Starting %s (%s) [env=%s]",
        settings.app_name,
        settings.app_version,
        settings.app_env,
    )
    yield
    get_engine().dispose()
    logger.info("Shutdown complete for %s", settings.app_name)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the GramLens FastAPI application."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    disable_docs = settings.app_env in {"staging", "production"}
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "GramLens — Rural Development Intelligence & Planning Platform API "
            "(Monitoring, Reporting, Public Demo & Government Workspaces)"
        ),
        docs_url=None if disable_docs else "/docs",
        redoc_url=None if disable_docs else "/redoc",
        openapi_url=None if disable_docs else "/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.api_rate_limiter = PostgresFixedWindowRateLimiter(
        get_engine(),
        settings.api_rate_limit_requests,
        settings.api_rate_limit_window_seconds,
    )
    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override

    allow_headers = ["Authorization", "Content-Type", "X-Request-ID"]
    if settings.app_env == "development" and settings.dev_local_auth_enabled:
        allow_headers.extend(["apikey", "x-client-info", "x-supabase-api-version"])

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        supplied_request_id = request.headers.get("X-Request-ID")
        try:
            request_id = (
                str(uuid.UUID(supplied_request_id)) if supplied_request_id else str(uuid.uuid4())
            )
        except ValueError:
            request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        api_prefix = settings.api_v1_prefix.rstrip("/")
        is_api_request = (
            request.url.path == api_prefix
            or request.url.path.startswith(f"{api_prefix}/")
        )
        if (
            is_api_request
            and request.method != "OPTIONS"
            and request.url.path != f"{api_prefix}/health"
        ):
            client_key = _extract_client_ip(request, settings)
            try:
                decision = await run_in_threadpool(
                    app.state.api_rate_limiter.consume,
                    client_key,
                )
            except SQLAlchemyError as error:
                logger.error(
                    "Shared API rate-limit store unavailable (%s); rejecting request",
                    type(error).__name__,
                    extra={"request_id": request_id},
                )
                response = JSONResponse(
                    status_code=503,
                    content={"detail": "Request protection is temporarily unavailable."},
                    headers={"Retry-After": "1"},
                )
            else:
                if decision.allowed:
                    response = await call_next(request)
                    response.headers["X-RateLimit-Limit"] = str(settings.api_rate_limit_requests)
                    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
                else:
                    response = JSONResponse(
                        status_code=429,
                        content={
                            "detail": "API request limit exceeded; retry after the window resets."
                        },
                        headers={
                            "Retry-After": str(decision.retry_after_seconds),
                            "X-RateLimit-Limit": str(settings.api_rate_limit_requests),
                            "X-RateLimit-Remaining": "0",
                        },
                    )
        else:
            response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.app_env in {"staging", "production"}:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={"request_id": request_id},
        )
        return response

    # Register CORSMiddleware after HTTP middleware so 429/503 early responses
    # still receive Access-Control-Allow-Origin headers in Starlette's LIFO stack.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=allow_headers,
    )

    register_exception_handlers(app)
    if settings.app_env == "development" and settings.dev_local_auth_enabled:
        app.include_router(create_dev_oidc_router(settings))
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
