"""Log level for the session probe every page load performs.

`GET /auth/me` on a cold load is how the frontend asks "am I signed in?".
For a signed-out visitor the answer is 401, and that is the single most common
outcome the API produces. Logged at WARNING it buried the warnings that matter:
the log read as a wall of auth failures while nothing was wrong.

The distinction that earns a warning is whether the caller was HOLDING a
session. No cookie means they never had one. A cookie that fails to validate is
expired, tampered with, or a rotated refresh token being replayed (§3.1).
"""

import logging

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_guest_session_probe_is_not_a_warning(client: AsyncClient, caplog):
    """A signed-out visitor loading the page must not produce a WARNING."""
    client.cookies.clear()
    with caplog.at_level(logging.DEBUG, logger="aushadhcheck"):
        assert (await client.get("/auth/me")).status_code == 401

    records = [r for r in caplog.records if "app_error" in r.getMessage()]
    assert records, "the 401 should still be logged, just not as a warning"
    assert all(
        r.levelno == logging.DEBUG for r in records
    ), f"expected DEBUG, got {[r.levelname for r in records]}"


@pytest.mark.asyncio
async def test_a_held_but_invalid_token_still_warns(client: AsyncClient, caplog):
    """Someone presenting a bad token is worth seeing — it may be a replay."""
    client.cookies.clear()
    client.cookies.set("ac_access", "not-a-real-token")
    with caplog.at_level(logging.DEBUG, logger="aushadhcheck"):
        assert (await client.get("/auth/me")).status_code == 401

    records = [r for r in caplog.records if "app_error" in r.getMessage()]
    assert records
    assert any(
        r.levelno == logging.WARNING for r in records
    ), f"expected WARNING, got {[r.levelname for r in records]}"
    client.cookies.clear()


@pytest.mark.asyncio
async def test_other_errors_are_unaffected(client: AsyncClient, caplog):
    """Only the session-probe paths are demoted; a real 401 elsewhere warns."""
    client.cookies.clear()
    with caplog.at_level(logging.DEBUG, logger="aushadhcheck"):
        assert (await client.get("/admin/stats")).status_code == 401

    records = [r for r in caplog.records if "app_error" in r.getMessage()]
    assert records
    assert any(
        r.levelno == logging.WARNING for r in records
    ), f"expected WARNING, got {[r.levelname for r in records]}"
