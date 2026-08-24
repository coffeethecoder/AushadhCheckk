"""Cache and rate-limiter tests (CLAUDE.md §3.1, §3.11).

The behaviour that matters here is what happens when Redis is *not* there.
Redis is optional by design — `REDIS_URL` empty is the supported local default —
and an outage must degrade the cache and the limiter rather than take the API
down with it. Those tests run everywhere.

The Redis-backed tests skip unless a server is actually reachable, so the suite
stays green on a laptop with nothing but Postgres running.
"""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from app.config import settings
from app.core.cache import Cache, cache, version_key
from app.core.rate_limit import RateLimiter, clear_all_limiters

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset():
    clear_all_limiters()
    cache.reset()
    yield
    clear_all_limiters()
    cache.reset()


async def _redis_reachable() -> bool:
    """Whether a real Redis is available for the optional tests below."""
    import redis.asyncio as aioredis
    from redis.exceptions import RedisError

    client = aioredis.from_url("redis://127.0.0.1:6379/0", socket_connect_timeout=0.25)
    try:
        await client.ping()
        return True
    except (RedisError, OSError):
        return False
    finally:
        await client.aclose()


# ---------------------------------------------------------------------------
# Degradation — these must pass with no Redis anywhere.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cache_disabled_is_a_silent_no_op(monkeypatch):
    """`REDIS_URL` empty means the cache does nothing and says nothing."""
    monkeypatch.setattr(settings, "REDIS_URL", "")
    local = Cache()

    assert await local.client() is None
    assert await local.get_json("ac:test:key") is None
    await local.set_json("ac:test:key", {"a": 1})  # must not raise
    assert await local.get_json("ac:test:key") is None
    assert local.enabled is False


@pytest.mark.asyncio
async def test_unreachable_redis_does_not_raise(monkeypatch):
    """A configured but dead Redis degrades to "not cached", never to an error.

    Port 1 is reserved and nothing listens there, so this exercises the real
    connection-failure path rather than a mocked one.
    """
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(settings, "REDIS_TIMEOUT_SECONDS", 0.05)
    local = Cache()

    assert await local.client() is None
    assert await local.get_json("ac:test:key") is None
    await local.set_json("ac:test:key", {"a": 1})
    # Having failed once it stops retrying, so the timeout is paid once, not
    # on every request for the rest of the outage.
    assert local._unavailable is True


@pytest.mark.asyncio
async def test_api_works_with_a_dead_redis(client: AsyncClient, monkeypatch):
    """The endpoints that use the cache keep answering when Redis is down."""
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(settings, "REDIS_TIMEOUT_SECONDS", 0.05)
    cache.reset()

    assert (await client.get("/batches/facets")).status_code == 200
    assert (await client.get("/batches/coverage")).status_code == 200
    assert (
        await client.post("/scan/manual", json={"batchNumber": "CACHE-DOWN-1"})
    ).status_code == 200


@pytest.mark.asyncio
async def test_limiter_falls_back_to_in_process(monkeypatch):
    """Without Redis the budget still applies — degraded, not absent.

    Failing open here would hand an attacker a free credential-stuffing window
    at exactly the moment the infrastructure is already unhealthy.
    """
    monkeypatch.setattr(settings, "REDIS_URL", "")
    limiter = RateLimiter("test_fallback", max_events=2, window_seconds=60)
    key = "someone@example.com"

    assert await limiter.is_limited(key) is False
    await limiter.record(key)
    assert await limiter.is_limited(key) is False
    await limiter.record(key)
    assert await limiter.is_limited(key) is True
    assert await limiter.retry_after_seconds(key) > 0

    await limiter.reset(key)
    assert await limiter.is_limited(key) is False


@pytest.mark.asyncio
async def test_login_lockout_still_applies_without_redis(client: AsyncClient):
    """End to end: the account limiter works on the real endpoint."""
    email = f"lockout-{uuid.uuid4().hex[:8]}@example.com"
    await client.post(
        "/auth/register",
        json={"name": "Locked", "email": email, "password": GOOD_PASSWORD, "role": "patient"},
    )

    statuses = [
        (
            await client.post("/auth/login", json={"email": email, "password": "wrong-password"})
        ).status_code
        for _ in range(settings.RATE_LIMIT_LOGIN_PER_ACCOUNT + 1)
    ]

    assert statuses[-1] == 429, "the account budget must still be enforced"
    blocked = await client.post("/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


def test_version_key_changes_with_the_registry_version():
    """A new ingest must produce new keys — that is the whole invalidation story."""
    before = version_key("facets", "2026-08-01T00:00:00Z")
    after = version_key("facets", "2026-09-01T00:00:00Z")

    assert before != after
    assert version_key("facets", None) == "ac:facets:none"

    # Keys stay whitespace-free: a datetime becomes epoch seconds and a
    # manufacturer name (which carries spaces and a postal address) is slugged,
    # so `redis-cli KEYS` and MONITOR output need no shell quoting.
    stamped = version_key("coverage", datetime(2026, 8, 23, 14, 52, 23, tzinfo=UTC))
    assert (
        stamped == f"ac:coverage:{int(datetime(2026, 8, 23, 14, 52, 23, tzinfo=UTC).timestamp())}"
    )
    assert " " not in stamped
    assert (
        version_key("mfgprofile", "v1", "SUN PHARMA LTD", 24)
        == "ac:mfgprofile:v1:SUN_PHARMA_LTD:24"
    )


# ---------------------------------------------------------------------------
# Redis-backed — skipped unless a server is actually running.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cache_round_trip_with_redis(monkeypatch):
    if not await _redis_reachable():
        pytest.skip("no Redis on 127.0.0.1:6379")

    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:6379/0")
    local = Cache()
    key = f"ac:test:{uuid.uuid4().hex}"

    await local.set_json(key, {"batches": 14320}, ttl=30)
    assert await local.get_json(key) == {"batches": 14320}

    await local.delete(key)
    assert await local.get_json(key) is None
    await local.close()


@pytest.mark.asyncio
async def test_limiter_budget_is_shared_through_redis(monkeypatch):
    """Two limiter instances = two workers. They must spend one budget."""
    if not await _redis_reachable():
        pytest.skip("no Redis on 127.0.0.1:6379")

    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:6379/0")
    cache.reset()

    name = f"test_shared_{uuid.uuid4().hex[:8]}"
    worker_a = RateLimiter(name, max_events=3, window_seconds=60)
    worker_b = RateLimiter(name, max_events=3, window_seconds=60)
    key = "shared@example.com"

    await worker_a.record(key)
    await worker_a.record(key)
    await worker_b.record(key)

    # Three events against a budget of three — spent, whichever worker asks.
    assert await worker_a.is_limited(key) is True
    assert await worker_b.is_limited(key) is True, "budget must not be per-process"

    await worker_a.reset(key)
    assert await worker_b.is_limited(key) is False
    await cache.close()
