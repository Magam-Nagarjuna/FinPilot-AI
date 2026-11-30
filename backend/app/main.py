"""FastAPI application entrypoint for FinPilot AI."""

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.agents.graph import close_all_checkpointer_pools
from app.api.v1.router import api_router
from app.core.config import configure_logging, settings
from app.core.database import engine
from app.core.exceptions import register_exception_handlers

configure_logging(debug=settings.DEBUG, log_level=settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


class RequestTelemetryMiddleware:
    """Assign X-Request-ID and log HTTP status and latency without exposing sensitive payloads."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        incoming_id = headers.get(b"x-request-id", b"").decode("latin-1", errors="ignore").strip()
        request_id = incoming_id[:64] if incoming_id else uuid.uuid4().hex[:16]
        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", "/"))
        t0 = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                raw_headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != b"x-request-id"
                ]
                raw_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "http_request method=%s path=%s status=%s duration_ms=%.2f request_id=%s",
                method,
                path,
                status_code,
                duration_ms,
                request_id,
            )


class _PayloadTooLargeError(Exception):
    pass


class PayloadSizeLimitMiddleware:
    """Reject HTTP requests whose declared or streamed body exceeds MAX_REQUEST_BODY_BYTES."""

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        content_length_raw = headers.get(b"content-length")
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw.decode("ascii"))
            except ValueError:
                content_length = -1
            if content_length > self.max_body_bytes:
                response = JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={
                        "error": {
                            "code": "payload_too_large",
                            "message": "Request payload exceeds the maximum permitted size.",
                        }
                    },
                )
                await response(scope, receive, send)
                return

        received_bytes = 0

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message.get("type") == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_body_bytes:
                    raise _PayloadTooLargeError()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _PayloadTooLargeError:
            response = JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={
                    "error": {
                        "code": "payload_too_large",
                        "message": "Request payload exceeds the maximum permitted size.",
                    }
                },
            )
            await response(scope, receive, send)


class SecurityHeadersMiddleware:
    """Attach standard security headers and strict auth cache directives to HTTP responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        scheme = str(scope.get("scheme", "http"))
        is_auth_route = path.startswith(f"{settings.API_V1_PREFIX}/auth")
        is_prod_or_https = scheme == "https" or settings.APP_ENV.lower() == "production"

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                extra: list[tuple[bytes, bytes]] = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"x-permitted-cross-domain-policies", b"none"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                ]
                if is_auth_route:
                    extra.extend(
                        [
                            (b"cache-control", b"no-store, max-age=0"),
                            (b"pragma", b"no-cache"),
                        ]
                    )
                if is_prod_or_https:
                    extra.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )

                existing_names = {name.lower() for name, _ in raw_headers}
                for hdr_name, hdr_val in extra:
                    if hdr_name not in existing_names:
                        raw_headers.append((hdr_name, hdr_val))
                message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup, database readiness check, and graceful shutdown."""
    logger.info(
        "Starting %s v%s (env=%s, ml_enabled=%s)",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
        settings.ML_ENABLED,
    )
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("PostgreSQL database connection pool verified.")
    except Exception as exc:
        logger.warning("Initial PostgreSQL connectivity check deferred (%s).", type(exc).__name__)
    try:
        yield
    finally:
        close_all_checkpointer_pools()
        await engine.dispose()
        logger.info("Shutdown complete for %s; database engine disposed.", settings.APP_NAME)


def create_application() -> FastAPI:
    """Construct and configure the FastAPI application."""
    is_prod = settings.APP_ENV.lower() == "production"
    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="FinPilot AI — Agentic Financial Intelligence Platform Backend API",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
        lifespan=lifespan,
    )

    application.add_middleware(
        PayloadSizeLimitMiddleware,
        max_body_bytes=settings.MAX_REQUEST_BODY_BYTES,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Requested-With",
            "X-Request-ID",
        ],
    )
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestTelemetryMiddleware)

    register_exception_handlers(application)
    application.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @application.get("/", tags=["Root"], summary="Service root metadata")
    async def read_root() -> dict[str, str]:
        return {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "status": "ok",
            "docs": "/docs",
            "api_v1": settings.API_V1_PREFIX,
        }

    return application


app = create_application()
