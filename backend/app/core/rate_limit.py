"""In-process rate limiting for authentication (CLAUDE.md §3.1, §3.11).

SCOPE: this is a single-process, in-memory limiter. It is correct for one
uvicorn worker and is *not* shared across workers or replicas — behind several
workers each holds its own budget, so the effective limit multiplies. Redis is
already in the compose files for this reason; move the backing store there
before running more than one worker. The reverse proxy applies its own
independent limit in front (infra/nginx/nginx.conf).
"""

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field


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


def _make_limiters() -> tuple[SlidingWindowLimiter, SlidingWindowLimiter]:
    """Build the account and IP limiters from settings."""
    from app.config import settings

    window = settings.RATE_LIMIT_LOGIN_WINDOW_MINUTES * 60
    return (
        SlidingWindowLimiter(
            max_events=settings.RATE_LIMIT_LOGIN_PER_ACCOUNT, window_seconds=window
        ),
        SlidingWindowLimiter(max_events=settings.RATE_LIMIT_LOGIN_PER_IP, window_seconds=window),
    )


# Per-account stops one account being ground down; per-IP stops one host
# spraying many accounts. Both are required (§3.1) — either alone leaves a gap.
login_account_limiter, login_ip_limiter = _make_limiters()


# Password-reset requests, per address. Unthrottled, this endpoint is a free
# way to send mail to any address on our behalf, and a way to flood someone's
# inbox. A hit still returns 204 so it cannot be used to probe for accounts.
def _make_reset_limiter() -> SlidingWindowLimiter:
    from app.config import settings

    return SlidingWindowLimiter(
        max_events=settings.RATE_LIMIT_RESET_PER_ACCOUNT,
        window_seconds=settings.RATE_LIMIT_RESET_WINDOW_MINUTES * 60,
    )


reset_request_limiter = _make_reset_limiter()


# Image uploads. The ML pipeline is expensive, so an unthrottled upload endpoint
# is a trivial denial-of-service vector (§3.4). Keyed per user when signed in
# and per IP otherwise, so a guest cannot spend a signed-in user's budget.
def _make_upload_limiter() -> SlidingWindowLimiter:
    from app.config import settings

    return SlidingWindowLimiter(
        max_events=settings.RATE_LIMIT_UPLOAD_PER_USER_PER_HOUR,
        window_seconds=3600,
    )


upload_limiter = _make_upload_limiter()


# DPDP data export. The most expensive read a single user can trigger — it walks
# their entire scan history, enrolments and alerts — and there is no legitimate
# reason to run it repeatedly. Keyed per account rather than per IP: this is a
# cost control on an authenticated action, not an anti-abuse measure.
export_limiter = SlidingWindowLimiter(max_events=5, window_seconds=3600)
