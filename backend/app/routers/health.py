"""Liveness and readiness probes (CLAUDE.md §3.11).

**These answer two different questions, and conflating them causes outages.**

`/health` (in `main`) is **liveness**: is the process up? It stays trivial on
purpose. A liveness check that queries the database fails during a brief DB
blip, the orchestrator kills the container, and a recoverable hiccup becomes a
restart loop that takes the whole service down.

`/ready` is **readiness**: can *this instance* serve traffic right now? It checks
the dependencies a request actually needs and answers 503 when they are missing,
so the instance leaves the load balancer without being killed. When the database
comes back it returns to service on its own.

Redis is deliberately **not** a readiness dependency. It is optional by design —
the app runs on Postgres alone — and failing readiness on a degraded cache would
turn an optimisation outage into a site outage. It is reported for operators to
see, never used to gate traffic.

Neither endpoint reports a version, a hostname, a connection string or a stack
trace (§3.11): a health endpoint is unauthenticated and is one of the first
things an attacker reads.
"""

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ml_client import ml_client
from app.core.cache import cache
from app.db import get_db
from app.schemas.health import ComponentHealth, ReadinessOut

logger = logging.getLogger("aushadhcheck.health")

router = APIRouter(tags=["health"])

DbSession = Annotated[AsyncSession, Depends(get_db)]

# A probe that hangs is worse than one that fails: the orchestrator's own
# timeout fires and it learns nothing about which component is at fault.
PROBE_TIMEOUT_SECONDS = 3.0


async def _database_ok(db: AsyncSession) -> bool:
    """Probe the SAME session pool a request would use.

    Deliberately not `check_db_connection()`, which opens its own connection
    from the module-level engine. Two reasons: a probe that exercises a
    different pool from the one serving traffic can report healthy while every
    real request fails, and that engine binds to the event loop that created it,
    so anything running more than one loop gets a false negative.
    """
    try:
        async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
            await db.execute(text("SELECT 1"))
        return True
    # Broad on purpose: a probe reports failure, it never raises.
    except Exception:
        return False


async def _ml_service_ok() -> bool:
    try:
        return await asyncio.wait_for(ml_client.is_available(), timeout=PROBE_TIMEOUT_SECONDS)
    # Broad on purpose: a probe reports failure, it never raises.
    except Exception:
        return False


async def _cache_state() -> str:
    """Redis: `up`, `down`, or `disabled` when no URL is configured.

    Three states rather than a boolean because "not configured" and "configured
    but unreachable" need different responses from an operator, and reporting
    the first as `down` would have someone chasing an outage that is not one.
    """
    from app.config import settings

    if not settings.REDIS_URL:
        return "disabled"
    try:
        client = await asyncio.wait_for(cache.client(), timeout=PROBE_TIMEOUT_SECONDS)
    # Broad on purpose: a probe reports failure, it never raises.
    except Exception:
        return "down"
    return "up" if client is not None else "down"


@router.get(
    "/ready",
    response_model=ReadinessOut,
    summary="Readiness probe",
    responses={503: {"model": ReadinessOut, "description": "Not ready to serve traffic"}},
)
async def ready(response: Response, db: DbSession) -> ReadinessOut:
    """Whether this instance can serve requests.

    **The database is the only hard dependency.** Without it nothing this API
    does works, so its absence means 503.

    The ML service being down does NOT fail readiness: every other route still
    works, and the scan flow already degrades to manual entry with a 503 from
    the upload endpoint itself. Taking an instance out of rotation because OCR
    is unavailable would remove verification, history and the registry along
    with it — a much larger outage than the one being reported.
    """
    database_ok, ml_ok, cache_state = await asyncio.gather(
        _database_ok(db), _ml_service_ok(), _cache_state()
    )

    result = ReadinessOut(
        ready=database_ok,
        database=ComponentHealth(status="up" if database_ok else "down", required=True),
        ml_service=ComponentHealth(status="up" if ml_ok else "down", required=False),
        cache=ComponentHealth(status=cache_state, required=False),
    )

    if not result.ready:
        # Logged so a flapping instance is visible in the logs rather than only
        # in the orchestrator's event history.
        logger.warning("readiness_failed database=down")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return result
