"""Pre-generate the plain-language explanations before a demo.

    .venv/bin/python scripts/warm_explanations.py            # top 10 reasons
    .venv/bin/python scripts/warm_explanations.py --limit 25
    .venv/bin/python scripts/warm_explanations.py --status   # what is already cached

WHY THIS IS NEEDED
The explanation is generated inline during a scan, under
`EXPLAIN_INLINE_BUDGET_SECONDS` — 1.2s, deliberately tight, because a recalled
verdict must stay inside the two-second claim and a slow gloss is worth dropping
rather than delaying the answer the user actually needs.

Free OpenRouter models do not reliably answer inside 1.2s, and they rate-limit:
measured on the current model, roughly two calls in five got through, and the
successful ones took 0.96s to 1.56s — straddling the budget. So a cold scan
usually shows no explanation at all.

Warming solves it completely. Cached explanations are served in about 5ms, so
after this runs the scan path never touches OpenRouter, never waits, and never
depends on the venue's network. Measured end to end: a recalled verdict with a
warm cache returns in 0.03s WITH its explanation.

WHY IT CALLS THE SERVICE AND NOT THE ENDPOINT
`POST /explain` is rate-limited in-app, and that limiter runs BEFORE the cache
lookup — so a warming loop through HTTP throttles itself. Going straight to
`ExplainService` skips the HTTP limiter (this is a local operator script, not a
request) while still using the same cache, the same validation, and the same
45-second timeout the endpoint gets.

REQUIREMENTS
Redis must be running, or nothing persists — `cache.py` silently does nothing
when it is unavailable, which is the right behaviour in production and a silent
no-op here. `--status` will tell you.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select

from app.config import settings
from app.core.cache import cache
from app.db import AsyncSessionLocal
from app.models.cdsco_alert import CDSCOAlert
from app.services.explain_service import ExplainService

# Free tiers throttle hard. Retry patiently rather than giving up — this runs
# before a demo, not in a request.
ATTEMPTS = 10
BACKOFF_SECONDS = 6


async def most_common_reasons(session, limit: int) -> list[tuple[str, int]]:
    rows = (
        await session.execute(
            select(CDSCOAlert.nsq_reason, func.count().label("n"))
            .where(CDSCOAlert.nsq_reason.isnot(None))
            .group_by(CDSCOAlert.nsq_reason)
            .order_by(func.count().desc())
            .limit(limit)
        )
    ).all()
    return [(r, n) for r, n in rows if r and r.strip()]


async def warm(limit: int, language: str) -> int:
    if not settings.OPENROUTER_API_KEY:
        print("OPENROUTER_API_KEY is not set — nothing to warm.")
        print("The app degrades cleanly without it: the explanation row is hidden.")
        return 1
    if not settings.REDIS_URL:
        print("REDIS_URL is not set. Without Redis nothing is cached and this is a no-op.")
        return 1

    async with AsyncSessionLocal() as session:
        reasons = await most_common_reasons(session, limit)
        service = ExplainService(session)

        print(f"Model: {settings.OPENROUTER_MODEL}")
        print(f"Warming the {len(reasons)} most common NSQ reasons in the registry.\n")

        warmed = 0
        for reason, count in reasons:
            for _ in range(ATTEMPTS):
                # No budget argument: this gets the endpoint's full timeout,
                # not the scan's 1.2s. Slow is fine here; slow is the point.
                if await service.explain(reason, require_known=False, language=language):
                    warmed += 1
                    print(f"  ok        ({count:>5} alerts)  {reason[:56]}")
                    break
                await asyncio.sleep(BACKOFF_SECONDS)
            else:
                print(f"  throttled ({count:>5} alerts)  {reason[:56]}")

    print(f"\n{warmed}/{len(reasons)} cached. Re-run to pick up the ones that were throttled.")
    print("Cached explanations last 7 days and are served in ~5ms.")
    return 0


async def status(limit: int, language: str) -> int:
    async with AsyncSessionLocal() as session:
        reasons = await most_common_reasons(session, limit)

    if not settings.REDIS_URL:
        print("REDIS_URL is not set — the cache is a no-op and nothing is stored.")
        return 1

    hits = 0
    print(f"Model: {settings.OPENROUTER_MODEL}\n")
    for reason, count in reasons:
        key = f"ac:explain:{settings.OPENROUTER_MODEL}:{language}:{reason}"
        cached = await cache.get_json(key)
        mark = "cached" if isinstance(cached, str) else "  —   "
        hits += isinstance(cached, str)
        print(f"  {mark}  ({count:>5} alerts)  {reason[:56]}")
    print(f"\n{hits}/{len(reasons)} warm.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="how many reasons to warm")
    parser.add_argument("--language", default="en")
    parser.add_argument("--status", action="store_true", help="report without calling the model")
    args = parser.parse_args()

    if args.status:
        return asyncio.run(status(args.limit, args.language))
    return asyncio.run(warm(args.limit, args.language))


if __name__ == "__main__":
    raise SystemExit(main())
