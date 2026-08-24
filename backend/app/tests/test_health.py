"""Liveness and readiness probe tests (CLAUDE.md §3.11).

The behaviour worth protecting is the split between the two probes. Liveness
must stay trivial — a liveness check that fails on a database blip gets the
container killed and turns a recoverable hiccup into a restart loop — while
readiness must actually fail when the database is gone, so the instance leaves
the load balancer instead.

The other thing under test is silence: neither endpoint may report a version, a
hostname, a connection string or an error detail.
"""

import pytest
from httpx import AsyncClient

from app.core.rate_limit import clear_all_limiters


@pytest.fixture(autouse=True)
def _reset_limiters():
    clear_all_limiters()
    yield
    clear_all_limiters()


@pytest.mark.asyncio
async def test_liveness_is_trivial_and_public(client: AsyncClient):
    """Up is up. No dependency is consulted, and no session is required."""
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_readiness_reports_each_dependency(client: AsyncClient):
    """Readiness names what it checked and which parts actually gate traffic."""
    response = await client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["database"] == {"status": "up", "required": True}
    # The ML service is reported but never gates readiness.
    assert body["mlService"]["required"] is False
    assert body["cache"]["required"] is False


@pytest.mark.asyncio
async def test_cache_is_disabled_not_down_when_unconfigured(client: AsyncClient, monkeypatch):
    """ "Not configured" and "configured but unreachable" are different answers.

    Reporting the first as `down` sends an operator chasing an outage that is
    not one — Redis being absent is the supported default.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "REDIS_URL", "")
    body = (await client.get("/ready")).json()

    assert body["cache"]["status"] == "disabled"
    assert body["ready"] is True, "an absent cache must never gate traffic"


@pytest.mark.asyncio
async def test_unreachable_cache_does_not_fail_readiness(client: AsyncClient, monkeypatch):
    """A degraded cache must not become a site outage.

    Redis is optional by design; the app runs on Postgres alone. Failing
    readiness here would remove every instance from rotation over an
    optimisation the system is built to survive without.
    """
    from app.config import settings
    from app.core.cache import cache

    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(settings, "REDIS_TIMEOUT_SECONDS", 0.05)
    cache.reset()

    body = (await client.get("/ready")).json()

    assert body["cache"]["status"] == "down"
    assert body["ready"] is True
    cache.reset()


@pytest.mark.asyncio
async def test_readiness_fails_503_when_the_database_is_gone(client: AsyncClient, monkeypatch):
    """The database is the only hard dependency, and its loss must show as 503.

    503 rather than 500: the instance is not broken, it simply cannot serve
    right now, and it should return to rotation on its own when the database
    comes back.
    """
    from app.routers import health as health_router

    async def _down(_db: object) -> bool:
        return False

    monkeypatch.setattr(health_router, "_database_ok", _down)

    response = await client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["database"]["status"] == "down"


@pytest.mark.asyncio
async def test_probes_leak_nothing_about_the_system(client: AsyncClient):
    """A health endpoint is unauthenticated and is read early by an attacker."""
    for path in ("/health", "/ready"):
        raw = (await client.get(path)).text.lower()
        for leak in ("postgres", "asyncpg", "traceback", "localhost", "5432", "version", "python"):
            assert leak not in raw, f"{path} leaked {leak!r}"
