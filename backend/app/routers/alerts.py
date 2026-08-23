"""Backward-channel alerts API router (P9).

Every route is owner-filtered inside its query (CLAUDE.md §3.2). An alert
belonging to someone else is a 404, never a 403 — a 403 would confirm the row
exists.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, OptionalUser
from app.db import get_db
from app.schemas.alerts import UnreadCount, UserAlertOut
from app.services.alert_service import AlertService

router = APIRouter(prefix="/alerts", tags=["alerts"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


# ---------------------------------------------------------------------------
# Literal paths stay ABOVE the `/{alert_id}` routes. FastAPI matches in
# declaration order, so `/unread-count` declared below a parameterised route
# would be swallowed by it and fail as "unread-count is not a UUID" — a 422 that
# reads like a validation bug rather than a routing one.
# ---------------------------------------------------------------------------
@router.get("", response_model=list[UserAlertOut], summary="Your backward-channel alerts")
async def list_alerts(
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[UserAlertOut]:
    """Alerts for batches this user scanned that were later flagged.

    Unread first, then newest. Dismissed alerts are excluded but not deleted —
    deleting them would let the next ingest sweep deliver the same alert again.
    """
    return await AlertService(db).inbox(user.id, limit=limit)


@router.get("/unread-count", response_model=UnreadCount, summary="Header-bell count")
async def unread_count(user: OptionalUser, db: DbSession) -> UnreadCount:
    """Unread alert count.

    Called on every authenticated page, so it stays a single COUNT. A guest gets
    `{"count": 0}` rather than a 401 — the header renders for everyone, and a
    401 here would make the console noisy enough to hide real failures.
    """
    count = await AlertService(db).unread_count(user.id if user else None)
    return UnreadCount(count=count)


@router.patch(
    "/{alert_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark one alert read",
)
async def mark_read(alert_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Mark one of your own alerts as read. Repeat calls are also 204."""
    if not await AlertService(db).mark_read(user.id, alert_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")


@router.patch(
    "/{alert_id}/dismiss",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Dismiss one alert",
)
async def dismiss(alert_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Hide one of your own alerts from the inbox. The row is kept."""
    if not await AlertService(db).dismiss(user.id, alert_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
