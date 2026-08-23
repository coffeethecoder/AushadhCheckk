"""Error-response tests for the global handler (CLAUDE.md §4, §3.11).

Two things are being protected here:

1. **Shape.** Every deliberate error returns `{detail, code}`. The frontend
   branches on `code`; if a route ever returns a bare string or a FastAPI
   `{"detail": ...}` without a code, that branching silently stops working.
2. **Silence.** An unexpected failure must never return a traceback, a
   database message, or anything else that describes our internals.
"""

import uuid

import pytest
import pytest_asyncio
from fastapi import APIRouter
from httpx import AsyncClient

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
    UnauthorizedError,
    UpstreamUnavailableError,
)
from app.core.rate_limit import login_account_limiter, login_ip_limiter
from app.main import app

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()
    yield
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()


# A throwaway router mounted once, so each exception class can be exercised
# through the real middleware stack rather than by calling the handler directly.
_probe = APIRouter(prefix="/__errtest", tags=["test"], include_in_schema=False)

_CASES = {
    "not-found": NotFoundError,
    "unauthorized": UnauthorizedError,
    "forbidden": ForbiddenError,
    "invalid": InvalidInputError,
    "conflict": ConflictError,
    "upstream": UpstreamUnavailableError,
}


@_probe.get("/{case}")
async def _raise(case: str) -> None:
    if case == "rate-limited":
        raise RateLimitedError("Slow down.", retry_after=42)
    if case == "boom":
        raise RuntimeError("connection to postgres://user:hunter2@db failed")
    raise _CASES[case]()


app.include_router(_probe)


@pytest.mark.parametrize(
    ("case", "expected_status", "expected_code"),
    [
        ("not-found", 404, "not_found"),
        ("unauthorized", 401, "unauthorized"),
        ("forbidden", 403, "forbidden"),
        ("invalid", 422, "invalid_input"),
        ("conflict", 409, "conflict"),
        ("upstream", 503, "upstream_unavailable"),
    ],
)
@pytest.mark.asyncio
async def test_every_error_returns_detail_and_code(
    client: AsyncClient, case: str, expected_status: int, expected_code: str
):
    """One response shape for every deliberate error."""
    response = await client.get(f"/__errtest/{case}")

    assert response.status_code == expected_status
    body = response.json()
    assert set(body) == {"detail", "code"}
    assert body["code"] == expected_code
    assert body["detail"]


@pytest.mark.asyncio
async def test_rate_limited_carries_retry_after(client: AsyncClient):
    """Without Retry-After a client can only guess, and guessing means retrying now."""
    response = await client.get("/__errtest/rate-limited")

    assert response.status_code == 429
    assert response.headers["retry-after"] == "42"
    assert response.json()["code"] == "rate_limited"


@pytest_asyncio.fixture
async def crash_client():
    """A client that lets the app's own 500 handler answer.

    The shared fixture uses `ASGITransport` at its default
    `raise_app_exceptions=True`, which re-raises an unhandled exception into the
    test instead of returning the response the handler produced. That default is
    right everywhere else — a test should not quietly pass over a crash — but it
    makes the 500 path itself untestable, so these two cases opt out.
    """
    from httpx import ASGITransport

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.mark.asyncio
async def test_unexpected_error_leaks_nothing(crash_client: AsyncClient):
    """An unhandled exception becomes a generic 500 — no traceback, no connection string."""
    response = await crash_client.get("/__errtest/boom")

    assert response.status_code == 500
    body = response.json()
    assert body == {"detail": "Something went wrong. Please try again.", "code": "internal_error"}

    raw = response.text
    for leak in ("postgres://", "hunter2", "RuntimeError", "Traceback"):
        assert leak not in raw


@pytest.mark.asyncio
async def test_error_responses_keep_cors_headers(crash_client: AsyncClient):
    """A 500 without CORS headers reads to the browser as a CORS failure.

    That sends whoever is debugging to the wrong layer entirely, which is the
    specific waste of an afternoon this handler exists to prevent.
    """
    origin = "http://localhost:5173"
    response = await crash_client.get("/__errtest/boom", headers={"Origin": origin})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"


@pytest.mark.asyncio
async def test_failed_refresh_expires_the_session_cookies(client: AsyncClient):
    """A rejected refresh must actually clear the cookies.

    This was previously written as `_clear_session_cookies(response)` before a
    raise, which never took effect: FastAPI merges that object into the
    *returned* response, and raising returns nothing. The browser kept sending a
    dead token for the full 30-day cookie lifetime.
    """
    response = await client.post("/auth/refresh", cookies={"ac_refresh": "not-a-real-token"})

    assert response.status_code == 401
    set_cookies = " ".join(response.headers.get_list("set-cookie"))
    assert "ac_access=" in set_cookies
    assert "ac_refresh=" in set_cookies
    # Expired, not reissued.
    assert "Max-Age=0" in set_cookies or "expires=Thu, 01 Jan 1970" in set_cookies.lower()


@pytest.mark.asyncio
async def test_real_route_errors_use_the_shared_shape(client: AsyncClient):
    """Spot-check a genuine route rather than only the probe."""
    response = await client.get(f"/batches/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Record not found", "code": "not_found"}
