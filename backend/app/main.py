"""FastAPI application entrypoint for AushadhCheck."""

import logging
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.core.cache import cache
from app.core.deps import ACCESS_COOKIE, REFRESH_COOKIE
from app.core.exceptions import AppError
from app.core.security import assert_signing_key_usable
from app.db import check_db_connection
from app.routers import (
    account,
    admin,
    alerts,
    auth,
    billing,
    explain,
    health,
    inventory,
    registry,
    reports,
    scan,
)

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

    # Release the Redis connection, if one was ever opened. Redis is optional
    # (REDIS_URL empty disables it), so this is a no-op in local development.
    await cache.close()


app = FastAPI(
    title="AushadhCheck API",
    description="Deterministic drug recall verification and batch lookup layer.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.api_docs_enabled else None,
    redoc_url="/redoc" if settings.api_docs_enabled else None,
    openapi_url="/openapi.json" if settings.api_docs_enabled else None,
)

# CORS middleware for secure frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# §3.7 headers on every API response. Production sent none: the frontend's
# nginx.conf set them, but Vercel and Render never read that file.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(_SECURITY_HEADERS)
    if settings.cookies_secure:  # HTTPS deployments only; HSTS over plain HTTP is ignored
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def _with_cors(request: Request, response: JSONResponse) -> JSONResponse:
    """Re-attach CORS headers to an error response.

    ServerErrorMiddleware sits OUTSIDE CORSMiddleware, so a response produced by
    an exception handler at this level does not pass back through it. Without
    these headers the browser reports a server error as a *CORS* failure and the
    real cause becomes invisible.
    """
    origin = request.headers.get("origin")
    if origin and origin in settings.cors_origins_list:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


# The two endpoints the frontend uses to ask "am I signed in?" on a cold load.
_SESSION_PROBE_PATHS = frozenset({"/auth/me", "/auth/refresh"})


def _is_routine_guest_401(request: Request, exc: AppError) -> bool:
    """True for the expected 401 a signed-out visitor gets on page load.

    Every visitor's first page view probes the session, so this is the single
    most common outcome the API produces. Logging it at WARNING buries the
    warnings that mean something — the log reads as a wall of auth failures
    while the app is working exactly as designed.

    A 401 with NO session cookie at all means the caller simply never had a
    session. A 401 while holding one is a different thing entirely — expired,
    tampered with, or a rotated refresh token being replayed (§3.1) — and that
    stays at WARNING, because it is worth seeing.
    """
    if exc.status_code != 401 or request.url.path not in _SESSION_PROBE_PATHS:
        return False
    return not (request.cookies.get(ACCESS_COOKIE) or request.cookies.get(REFRESH_COOKIE))


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Map a deliberate application error to its response (CLAUDE.md §4).

    Services raise `AppError` subclasses and never import `HTTPException`, so
    business logic stays callable from a script or a test without the web
    framework. Everything a client is meant to see arrives through here; anything
    else falls to the handler below and becomes a generic 500.

    Logged at WARNING with no stack trace — these are expected outcomes, and a
    404 that prints a traceback trains people to ignore tracebacks.
    """
    logger.log(
        logging.DEBUG if _is_routine_guest_401(request, exc) else logging.WARNING,
        "app_error path=%s method=%s code=%s status=%s",
        request.url.path,
        request.method,
        exc.code,
        exc.status_code,
    )
    response = JSONResponse(status_code=exc.status_code, content=exc.payload())
    for header, value in exc.headers.items():
        response.headers[header] = value
    for cookie in exc.clear_cookies:
        response.delete_cookie(cookie, path="/", samesite=settings.cookie_samesite)
    return _with_cors(request, response)


@app.exception_handler(DBAPIError)
async def database_input_error_handler(request: Request, exc: DBAPIError) -> JSONResponse:
    """A character Postgres cannot store (a NUL byte, SQLSTATE 22021) is bad input.

    It reached the database from any free-text field — a search term, a drug
    name — and surfaced as a 500. That is the client's input, so answer 422.
    Every other database error is a genuine fault and stays a 500.
    """
    if getattr(exc.orig, "sqlstate", None) != "22021":
        return await unhandled_exception_handler(request, exc)
    logger.warning("invalid_character path=%s method=%s", request.url.path, request.method)
    response = JSONResponse(
        status_code=422,
        content={"detail": "That contains a character we can't accept.", "code": "invalid_input"},
    )
    return _with_cors(request, response)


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
    return _with_cors(request, response)


# Mount Routers
app.include_router(auth.router)
app.include_router(scan.router)
app.include_router(registry.router)
app.include_router(alerts.router)
app.include_router(account.router)
app.include_router(inventory.router)
app.include_router(inventory.pharmacy_router)
app.include_router(billing.router)
app.include_router(reports.router)
app.include_router(explain.router)
app.include_router(health.router)
app.include_router(admin.router)


@app.get("/health", tags=["health"])
async def liveness() -> dict[str, str]:
    """Liveness probe: is the process up?

    Stays trivial on purpose. A liveness check that touches the database fails
    during a brief DB blip, the orchestrator kills the container, and a
    recoverable hiccup becomes a restart loop. Dependency checking belongs in
    `/ready` (app/routers/health.py), which takes an instance out of rotation
    instead of killing it.
    """
    return {"status": "ok"}
