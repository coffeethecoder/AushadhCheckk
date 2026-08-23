"""FastAPI application entrypoint for AushadhCheck."""

import logging
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.core.security import assert_signing_key_usable
from app.db import check_db_connection
from app.routers import account, admin, alerts, auth, registry, scan

logger = logging.getLogger("aushadhcheck")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """FastAPI application lifecycle managing startup database verification and teardown."""
    # Check the signing key at BOOT, not on the first sign-in. Left to
    # request time, a placeholder secret surfaces as a 500 on /auth/register —
    # and because an unhandled error carries no CORS headers, the browser
    # reports it as a CORS failure, which sends people hunting in the wrong
    # place entirely.
    try:
        assert_signing_key_usable()
    except RuntimeError as exc:
        sys.stderr.write(f"\n[AushadhCheck ERROR] {exc}\n\n")

    try:
        is_connected = await check_db_connection()
        if not is_connected:
            sys.stderr.write(
                "\n[AushadhCheck WARNING] Could not establish initial connection to PostgreSQL.\n"
                "Please verify your database credentials in 'backend/.env' (see 'backend/.env.example').\n\n"
            )
    except Exception as exc:
        sys.stderr.write(
            f"\n[AushadhCheck ERROR] Database connection failed: {exc}\n"
            "Please check that PostgreSQL is running and your credentials in 'backend/.env' match your local database role.\n\n"
        )
    yield


app = FastAPI(
    title="AushadhCheck API",
    description="Deterministic drug recall verification and batch lookup layer.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)

# CORS middleware for secure frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Turn any unhandled error into a generic JSON 500 (CLAUDE.md §4, §3.11).

    Two reasons this exists:

    1. **Never leak a traceback to a client.** The detail below is deliberately
       useless to an attacker; the real error goes to the log.
    2. **Keep CORS headers on failures.** An exception that escapes to Starlette's
       ServerErrorMiddleware produces a bare 500 with no `Access-Control-Allow-Origin`,
       so a browser reports a server crash as a *CORS* error and the actual cause
       is invisible. Returning a real response here means it travels back out
       through CORSMiddleware and the browser can show the 500.
    """
    logger.exception(
        "unhandled_error path=%s method=%s type=%s",
        request.url.path,
        request.method,
        type(exc).__name__,
    )
    response = JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong. Please try again.", "code": "internal_error"},
    )
    # ServerErrorMiddleware sits OUTSIDE CORSMiddleware, so a handler at this
    # level has to attach the headers itself or the browser sees a CORS error.
    origin = request.headers.get("origin")
    if origin and origin in settings.cors_origins_list:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


# Mount Routers
app.include_router(auth.router)
app.include_router(scan.router)
app.include_router(registry.router)
app.include_router(alerts.router)
app.include_router(account.router)
app.include_router(admin.router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe returning operational status."""
    return {"status": "ok"}
