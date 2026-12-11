"""Rate limiting (CLAUDE.md §3.1, §3.11).

Shared across processes when Redis is configured, in-process when it is not.

The in-memory limiter below is correct for a single uvicorn worker and wrong for
several: each worker would hold its own budget, so a limit of 5 becomes 5N.
`RateLimiter` puts the counter in Redis when `REDIS_URL` is set, which makes the
budget shared and survive a restart.

**When Redis is unreachable we fall back to the in-process window rather than
failing open.** Both alternatives are worse: no limit at all hands an attacker a
free credential-stuffing window precisely when infrastructure is already
struggling, and refusing every request turns a cache outage into a total
outage. A per-worker budget is a degraded limit, not an absent one.

Deployed on Render, nothing in front applies a rate limit of its own, so this
IS the control. The EC2 plan put an nginx limit in front as a second layer; if
the app ever moves back behind a proxy you run, add one there too.
"""

import contextlib
import hashlib
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from redis.exceptions import RedisError

from app.core.cache import cache

logger = logging.getLogger("aushadhcheck.ratelimit")


@dataclass
class SlidingWindowLimiter:
    """Fixed number of events per key within a sliding time window."""

    max_events: int
    window_seconds: int
    _events: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def _prune(self, key: str, now: float) -> deque[float]:
        events = self._events[key]
        cutoff = now - self.window_seconds
        while events and events[0] <= cutoff:
            events.popleft()
        return events

    def is_limited(self, key: str) -> bool:
        """True when `key` has already spent its budget. Does not consume."""
        return len(self._prune(key, time.monotonic())) >= self.max_events

    def record(self, key: str) -> None:
        """Count one failed attempt against `key`."""
        now = time.monotonic()
        self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        """Clear a key's history — called on a successful login, so a legitimate
        user who mistyped twice is not still carrying those attempts."""
        self._events.pop(key, None)

    def retry_after_seconds(self, key: str) -> int:
        """Whole seconds until `key` regains an attempt."""
        events = self._prune(key, time.monotonic())
        if len(events) < self.max_events:
            return 0
        return max(1, int(self.window_seconds - (time.monotonic() - events[0])) + 1)


class RateLimiter:
    """A sliding window shared through Redis, with an in-process fallback.

    Same semantics as `SlidingWindowLimiter` — N events per key per window — but
    the counter lives in Redis when one is configured, so every worker and
    replica spends the same budget.

    Implemented with a sorted set per key: members are timestamps, expired ones
    are trimmed on each read, and the set expires on its own so an idle key
    costs nothing. `record` and `is_limited` are separate calls (rather than one
    atomic INCR) because the caller decides what counts: a *failed* login is
    charged, a successful one is not.
    """

    def __init__(self, name: str, max_events: int, window_seconds: int) -> None:
        self.name = name
        self.max_events = max_events
        self.window_seconds = window_seconds
        # Also the fallback when Redis is unreachable.
        self._local = SlidingWindowLimiter(max_events=max_events, window_seconds=window_seconds)

    def _key(self, key: str) -> str:
        """Redis key for one limited subject.

        The subject is hashed. Limiter keys are email addresses, user ids and IP
        addresses, and an unhashed key puts all three in plain sight of anyone
        running `redis-cli KEYS` or `MONITOR`, and in any memory dump — a
        readable list of who has been failing sign-ins. §3.9 says hold the
        minimum, and a limiter only ever needs to compare a subject to itself,
        never to read it back.

        The in-process fallback still keys on the raw value, which is correct:
        it never leaves the process and hashing there would only cost time.
        """
        digest = hashlib.sha256(f"{self.name}:{key}".encode()).hexdigest()[:24]
        return f"ac:rl:{self.name}:{digest}"

    async def _redis(self):
        return await cache.client()

    async def is_limited(self, key: str) -> bool:
        """True when `key` has already spent its budget. Does not consume."""
        client = await self._redis()
        if client is None:
            return self._local.is_limited(key)
        try:
            now = time.time()
            redis_key = self._key(key)
            await client.zremrangebyscore(redis_key, 0, now - self.window_seconds)
            return int(await client.zcard(redis_key)) >= self.max_events
        except (RedisError, OSError) as exc:
            logger.warning("ratelimit.degraded op=is_limited type=%s", type(exc).__name__)
            return self._local.is_limited(key)

    async def record(self, key: str) -> None:
        """Count one event against `key`."""
        client = await self._redis()
        if client is None:
            self._local.record(key)
            return
        try:
            now = time.time()
            redis_key = self._key(key)
            pipe = client.pipeline()
            # The member has to be unique or two events in the same millisecond
            # collapse into one and the budget silently doubles.
            pipe.zadd(redis_key, {f"{now}:{id(key)}:{time.monotonic_ns()}": now})
            pipe.zremrangebyscore(redis_key, 0, now - self.window_seconds)
            pipe.expire(redis_key, self.window_seconds + 1)
            await pipe.execute()
        except (RedisError, OSError) as exc:
            logger.warning("ratelimit.degraded op=record type=%s", type(exc).__name__)
            self._local.record(key)

    async def reset(self, key: str) -> None:
        """Clear a key's history — called after a successful login, so someone
        who mistyped twice is not still carrying those attempts."""
        self._local.reset(key)
        client = await self._redis()
        if client is None:
            return
        with contextlib.suppress(RedisError, OSError):
            await client.delete(self._key(key))

    async def retry_after_seconds(self, key: str) -> int:
        """Whole seconds until `key` regains an attempt."""
        client = await self._redis()
        if client is None:
            return self._local.retry_after_seconds(key)
        try:
            oldest = await client.zrange(self._key(key), 0, 0, withscores=True)
            if not oldest:
                return 0
            _, score = oldest[0]
            return max(1, int(self.window_seconds - (time.time() - float(score))) + 1)
        except (RedisError, OSError):
            return self._local.retry_after_seconds(key)

    def clear(self) -> None:
        """Drop in-process state. Used by tests, which run without Redis."""
        self._local._events.clear()


def _make_limiters() -> tuple[RateLimiter, RateLimiter]:
    """Build the account and IP limiters from settings."""
    from app.config import settings

    window = settings.RATE_LIMIT_LOGIN_WINDOW_MINUTES * 60
    return (
        RateLimiter("login_account", settings.RATE_LIMIT_LOGIN_PER_ACCOUNT, window),
        RateLimiter("login_ip", settings.RATE_LIMIT_LOGIN_PER_IP, window),
    )


# Per-account stops one account being ground down; per-IP stops one host
# spraying many accounts. Both are required (§3.1) — either alone leaves a gap.
login_account_limiter, login_ip_limiter = _make_limiters()


# Password-reset requests, per address. Unthrottled, this endpoint is a free
# way to send mail to any address on our behalf, and a way to flood someone's
# inbox. A hit still returns 204 so it cannot be used to probe for accounts.
def _make_reset_limiter() -> RateLimiter:
    from app.config import settings

    return RateLimiter(
        "password_reset",
        settings.RATE_LIMIT_RESET_PER_ACCOUNT,
        settings.RATE_LIMIT_RESET_WINDOW_MINUTES * 60,
    )


reset_request_limiter = _make_reset_limiter()


# Image uploads. The ML pipeline is expensive, so an unthrottled upload endpoint
# is a trivial denial-of-service vector (§3.4). Keyed per user when signed in
# and per IP otherwise, so a guest cannot spend a signed-in user's budget.
def _make_upload_limiter() -> RateLimiter:
    from app.config import settings

    return RateLimiter("upload", settings.RATE_LIMIT_UPLOAD_PER_USER_PER_HOUR, 3600)


upload_limiter = _make_upload_limiter()


# DPDP data export. The most expensive read a single user can trigger — it walks
# their entire scan history, enrolments and alerts — and there is no legitimate
# reason to run it repeatedly. Keyed per account rather than per IP: this is a
# cost control on an authenticated action, not an anti-abuse measure.
export_limiter = RateLimiter("account_export", max_events=5, window_seconds=3600)


# Problem reports. The ONLY unauthenticated write in the system, so this is the
# one limiter standing between the inbox and anyone with a script. Per IP, since
# there is no account to key on.
report_limiter = RateLimiter("report", max_events=10, window_seconds=3600)


# Explanations. Every cache miss costs a model call, so an unthrottled endpoint
# here is a billing denial-of-service as much as a load one (§3.6).
explain_limiter = RateLimiter("explain", max_events=30, window_seconds=3600)


ALL_LIMITERS = (
    login_account_limiter,
    login_ip_limiter,
    reset_request_limiter,
    upload_limiter,
    export_limiter,
    report_limiter,
    explain_limiter,
)


def clear_all_limiters() -> None:
    """Reset every limiter's in-process state. For tests."""
    for limiter in ALL_LIMITERS:
        limiter.clear()


async def clear_all_limiters_async() -> None:
    """Reset in-process state AND the shared Redis budgets. For tests.

    Redis state deliberately survives a process restart in production — that is
    the entire point of moving the budget there — which means it also survives
    between tests. Without this, running the suite with REDIS_URL set leaks
    spent budgets from one test into the next and unrelated tests start
    answering 429.
    """
    clear_all_limiters()

    client = await cache.client()
    if client is None:
        return
    with contextlib.suppress(RedisError, OSError):
        keys = await client.keys("ac:*")
        if keys:
            await client.delete(*keys)
