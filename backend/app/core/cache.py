"""Redis connection and JSON cache (CLAUDE.md §3.11).

**Redis is optional and must stay optional.** `REDIS_URL` empty means disabled,
which is the local-development default — the app runs on Postgres alone. When it
is configured, it backs the rate limiters and caches the State B aggregations.

Every operation here is best-effort. A cache that takes the site down when it
becomes unavailable is worse than no cache, so a connection failure, a timeout
or a malformed value all degrade to "not cached" and the caller recomputes. The
one thing we never do is let a Redis error reach the request handler.

Timeouts are deliberately short (250ms by default). Redis is meant to be faster
than the query it replaces; if it is slower, waiting on it is pure loss.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
from datetime import datetime
from typing import Any

import redis.asyncio as aioredis
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger("aushadhcheck.cache")


class Cache:
    """A JSON cache over Redis that silently does nothing when unavailable.

    State is per-process: the client is created lazily on first use and reused,
    so an app that never touches the cache never opens a connection.
    """

    def __init__(self) -> None:
        self._client: Redis | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._checked = False
        # Once a connection attempt fails we stop trying for the process
        # lifetime rather than paying the timeout on every request. A restart
        # (or a deploy) re-arms it; that is the right granularity for something
        # that is an optimisation, not a dependency.
        self._unavailable = False

    @property
    def enabled(self) -> bool:
        """Whether Redis is configured at all."""
        return bool(settings.REDIS_URL) and not self._unavailable

    async def client(self) -> Redis | None:
        """The shared client, or None when Redis is disabled or unreachable."""
        if not settings.REDIS_URL or self._unavailable:
            return None

        # A redis-py connection pool binds to the event loop that created it;
        # using it from a different loop raises "attached to a different loop".
        # Under uvicorn there is one loop for the process lifetime so a cached
        # client is safe, but a script calling asyncio.run() twice — or a test
        # suite that builds a loop per test — gets a second loop and a broken
        # client. Rebuild rather than assume there is only ever one loop.
        running = asyncio.get_running_loop()
        if self._client is not None:
            if self._loop is running:
                return self._client
            # Abandon the old client: its loop is gone, so awaiting aclose()
            # here would itself fail. Dropping the reference lets it be
            # collected with the loop it belonged to.
            self._client = None
            self._loop = None

        try:
            client: Redis = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_timeout=settings.REDIS_TIMEOUT_SECONDS,
                socket_connect_timeout=settings.REDIS_TIMEOUT_SECONDS,
            )
            await client.ping()
        except (RedisError, OSError) as exc:
            # Log the class, never the URL — it may carry credentials (§3.8).
            logger.warning("cache.unavailable type=%s", type(exc).__name__)
            self._unavailable = True
            return None

        self._client = client
        self._loop = running
        self._checked = True
        return client

    async def get_json(self, key: str) -> Any | None:
        """Read and decode a cached value, or None on any failure."""
        client = await self.client()
        if client is None:
            return None
        try:
            raw = await client.get(key)
        except (RedisError, OSError) as exc:
            logger.warning("cache.get_failed type=%s", type(exc).__name__)
            return None
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # A value we cannot parse is a value we do not trust. Drop it rather
            # than letting a stale encoding poison every subsequent read.
            logger.warning("cache.corrupt_value key=%s", key)
            await self.delete(key)
            return None

    async def set_json(self, key: str, value: Any, *, ttl: int | None = None) -> None:
        """Store a value. Failure is ignored — the caller already has the data."""
        client = await self.client()
        if client is None:
            return
        try:
            await client.set(
                key,
                json.dumps(value, default=str),
                ex=ttl if ttl is not None else settings.CACHE_TTL_SECONDS,
            )
        except (RedisError, OSError, TypeError) as exc:
            logger.warning("cache.set_failed type=%s", type(exc).__name__)

    async def delete(self, key: str) -> None:
        """Remove one key, best effort."""
        client = await self.client()
        if client is None:
            return
        with contextlib.suppress(RedisError, OSError):
            await client.delete(key)

    async def close(self) -> None:
        """Release the connection on shutdown."""
        if self._client is not None:
            with contextlib.suppress(RedisError, OSError, RuntimeError):
                await self._client.aclose()
            self._client = None
            self._loop = None
            self._checked = False

    def reset(self) -> None:
        """Forget the cached client and the unavailable flag. For tests."""
        self._client = None
        self._loop = None
        self._checked = False
        self._unavailable = False


cache = Cache()


def version_key(prefix: str, version: object, *parts: object) -> str:
    """Build a cache key stamped with the registry version.

    The aggregations this cache holds change only on ingest, so the key carries
    the last-ingest timestamp rather than the code invalidating anything. A new
    ingest simply produces new keys and the old ones expire on their TTL. There
    is no "forgot to invalidate" failure mode, which is the one this kind of
    cache always eventually has.
    """
    stamp = _stamp(version)
    tail = ":".join(_slug(p) for p in parts)
    return f"ac:{prefix}:{stamp}:{tail}" if tail else f"ac:{prefix}:{stamp}"


def _stamp(version: object) -> str:
    """Compact a version marker into something key-safe.

    A datetime stringifies to `2026-08-23 14:52:23.779725+00:00` — spaces and
    colons in a key are legal but make `redis-cli KEYS`, MONITOR output and any
    shell one-liner needlessly awkward to quote. Integer epoch seconds carry the
    same information.
    """
    if version is None:
        return "none"
    if isinstance(version, datetime):
        return str(int(version.timestamp()))
    return _slug(version)


# Beyond this, a key part is hashed rather than inlined.
_MAX_KEY_PART = 48


def _slug(value: object) -> str:
    """Whitespace-free, length-bounded form of a key part.

    CDSCO publishes the manufacturer as one field holding the legal entity *and*
    its full postal address, so a name arrives like

        SRS MEDITECH LTD., I-14, UPSIDC, SITE-V, KASNA, GREATER NOIDA-201306…

    Inlining that produces a 130-character key for every manufacturer profile.
    Long parts are therefore hashed: 64 bits of SHA-256 is far more collision
    headroom than a registry of this size needs, and the prefix still says which
    kind of key it is. Short parts stay readable, because being able to eyeball
    `redis-cli KEYS` is worth keeping where it costs nothing.
    """
    text = "_".join(str(value).split())
    if len(text) <= _MAX_KEY_PART:
        return text
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
