"""Admin API router (CLAUDE.md §3.2).

Every route here sits behind `require_admin`, enforced server-side. Hiding the
/admin route in React is a UX affordance, never authorization.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_admin
from app.db import get_db
from app.models.user import User
from app.schemas.admin import AdminActivity, AdminStats
from app.schemas.review import (
    ApproveRequest,
    AuditResults,
    RejectRequest,
    ReviewItemOut,
    ReviewResults,
    ReviewSort,
    ReviewStatusFilter,
)
from app.services.admin_service import AdminService
from app.services.review_service import ReviewService

router = APIRouter(prefix="/admin", tags=["admin"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]


@router.get("/stats", response_model=AdminStats, summary="Operational counters")
async def stats(_admin: AdminUser, db: DbSession) -> AdminStats:
    """Registry size, scan volume and verdict split.

    Fields we cannot measure yet come back as null rather than a placeholder —
    `parse_accuracy` above all. Quoting an unmeasured accuracy figure on an
    admin dashboard is how it ends up in a slide.
    """
    return await AdminService(db).stats()


@router.get("/activity", response_model=AdminActivity, summary="Ingest and publication history")
async def activity(
    _admin: AdminUser,
    db: DbSession,
    months: Annotated[int, Query(ge=1, le=60)] = 6,
    ingests: Annotated[int, Query(ge=1, le=50)] = 5,
) -> AdminActivity:
    """Real alert-publication history and the actual ingest records.

    Both windows are bounded server-side (§3.3): an unbounded range here is a
    cheap way to make the database group over the whole alert table.
    """
    return await AdminService(db).activity(months=months, ingests=ingests)


# ---------------------------------------------------------------------------
# Review queue — the human gate in front of the registry (Invariant I3).
#
# Literal paths stay ABOVE any parameterised route, and every decision writes an
# immutable audit record in the same transaction (§3.11).
# ---------------------------------------------------------------------------


@router.get("/review", response_model=ReviewResults, summary="Rows awaiting review")
async def review_queue(
    _admin: AdminUser,
    db: DbSession,
    status: ReviewStatusFilter = "pending",
    q: Annotated[str | None, Query(max_length=200)] = None,
    ingest_run: Annotated[str | None, Query(max_length=64)] = None,
    sort: ReviewSort = "oldest",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ReviewResults:
    """Parsed rows that could not be committed automatically.

    Oldest first by default: worked newest-first, the rows that have been keeping
    an alert out of the registry longest would sit at the bottom forever.

    `status` and `sort` are Literals, so an unknown value is a 422 before any SQL
    is built, and the repository maps the sort to a hard-coded column object
    rather than passing a string through (§3.3).
    """
    return await ReviewService(db).search(
        status=status, q=q, ingest_run=ingest_run, sort=sort, page=page, limit=limit
    )


@router.get("/audit", response_model=AuditResults, summary="Privileged-action trail")
async def audit_trail(
    _admin: AdminUser,
    db: DbSession,
    action: Annotated[str | None, Query(max_length=64)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditResults:
    """Who did what, when. Append-only — nothing edits or deletes these."""
    return await ReviewService(db).audit_trail(action=action, page=page, limit=limit)


@router.post(
    "/review/{item_id}/approve",
    response_model=ReviewItemOut,
    summary="Commit a queued row to the registry",
)
async def approve_item(
    item_id: uuid.UUID,
    payload: ApproveRequest,
    admin: AdminUser,
    db: DbSession,
) -> ReviewItemOut:
    """Approve one queued row, optionally with reviewer corrections.

    A row already decided returns 409 rather than being silently decided twice —
    two admins working the queue at once must not overwrite each other.
    """
    return await ReviewService(db).approve(item_id, admin, payload.draft)


@router.post(
    "/review/{item_id}/reject",
    response_model=ReviewItemOut,
    summary="Reject a queued row",
)
async def reject_item(
    item_id: uuid.UUID,
    payload: RejectRequest,
    admin: AdminUser,
    db: DbSession,
) -> ReviewItemOut:
    """Reject one queued row. A reason is required and is recorded."""
    return await ReviewService(db).reject(item_id, admin, payload.reason)
