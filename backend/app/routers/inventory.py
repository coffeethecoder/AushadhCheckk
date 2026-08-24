"""Pharmacist inventory API (P12-P15).

Every route requires a pharmacist (or admin — named explicitly, since there is
no implicit privilege inheritance) and every query is owner-scoped inside the
SQL. The role guard on the React route is a UX affordance; this is the control.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_pharmacist
from app.core.exceptions import NotFoundError
from app.db import get_db
from app.models.inventory import InventoryStatus
from app.models.user import User
from app.schemas.inventory import (
    BulkCheckRequest,
    BulkCheckResult,
    BulkImportRequest,
    BulkImportResult,
    CheckRequest,
    InventoryItemOut,
    InventoryPatch,
    InventoryResults,
    NewInventoryItem,
    PharmacySummary,
)
from app.schemas.verification import BatchRecordOut
from app.services.inventory_service import InventoryService

router = APIRouter(prefix="/inventory", tags=["inventory"])
pharmacy_router = APIRouter(prefix="/pharmacy", tags=["inventory"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
Pharmacist = Annotated[User, Depends(require_pharmacist)]


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


@pharmacy_router.get("/summary", response_model=PharmacySummary, summary="Dashboard counts")
async def pharmacy_summary(user: Pharmacist, db: DbSession) -> PharmacySummary:
    """Stock totals for this pharmacy.

    Deliberately no combined "clear" count: `no_alert_on_record` is reported
    under its own name, never folded into a reassuring total (Invariant I2).
    """
    return await InventoryService(db).summary(user.id)


@pharmacy_router.get(
    "/relevant-alerts",
    response_model=list[BatchRecordOut],
    summary="Alerts from manufacturers you stock",
)
async def relevant_alerts(
    user: Pharmacist,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 5,
) -> list[BatchRecordOut]:
    """Published alerts filtered to this pharmacy's own suppliers.

    Without the stock filter this is the public feed; with it, it is the reason
    a pharmacist opens the app.
    """
    return await InventoryService(db).relevant_alerts(user.id, limit)


# ---------------------------------------------------------------------------
# Stock. Literal paths stay ABOVE `/{item_id}` — FastAPI matches in declaration
# order, so `/check` declared below it would be swallowed and fail as "check is
# not a valid UUID", a 422 that reads like a schema bug rather than a routing one.
# ---------------------------------------------------------------------------


@router.get("", response_model=InventoryResults, summary="Your stock")
async def list_inventory(
    user: Pharmacist,
    db: DbSession,
    status_filter: Annotated[InventoryStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> InventoryResults:
    """This pharmacy's own stock, owner-filtered inside the query."""
    return await InventoryService(db).list_items(
        user.id,
        status=status_filter.value if status_filter else None,
        q=q,
        page=page,
        limit=limit,
    )


@router.post(
    "",
    response_model=InventoryItemOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add one item",
)
async def create_item(
    payload: NewInventoryItem, user: Pharmacist, db: DbSession
) -> InventoryItemOut:
    """Add one item and check it against the registry immediately."""
    return await InventoryService(db).create(user.id, payload)


@router.post("/check", response_model=list[InventoryItemOut], summary="Re-check items")
async def check_items(
    payload: CheckRequest, user: Pharmacist, db: DbSession
) -> list[InventoryItemOut]:
    """Re-check selected items. Ids you do not own are absent from the result."""
    return await InventoryService(db).check(user.id, payload.ids)


@router.post(
    "/bulk-check",
    response_model=list[BulkCheckResult],
    summary="Check a parsed CSV without importing",
)
async def bulk_check(
    payload: BulkCheckRequest, _user: Pharmacist, db: DbSession
) -> list[BulkCheckResult]:
    """Check uploaded rows against the registry. **Writes nothing** (P14).

    The pharmacist reviews the outcome and then chooses to import. Writing here
    would mean an accidental upload silently becomes their stock list.
    """
    return await InventoryService(db).bulk_check(payload.rows)


@router.post("/bulk", response_model=BulkImportResult, summary="Import checked rows")
async def bulk_import(
    payload: BulkImportRequest, user: Pharmacist, db: DbSession
) -> BulkImportResult:
    """Write reviewed rows into stock, re-checking each one server-side.

    The verdict the client sends back is not trusted: it is a client-supplied
    claim, and this one decides whether a box comes off a shelf.
    """
    return await InventoryService(db).bulk_import(user.id, payload.rows)


@router.patch("/{item_id}", response_model=InventoryItemOut, summary="Edit or act on an item")
async def update_item(
    item_id: uuid.UUID, payload: InventoryPatch, user: Pharmacist, db: DbSession
) -> InventoryItemOut:
    """Edit one of your own items, or record what you did about a flag.

    The action is recorded, never recommended (Invariant I6).
    """
    return await InventoryService(db).update(item_id, user.id, payload)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove an item")
async def delete_item(item_id: uuid.UUID, user: Pharmacist, db: DbSession) -> None:
    """Delete one of your own items.

    Another pharmacy's id is a 404, not a 403: a 403 would confirm the row
    exists, which already leaks that someone stocks that batch.
    """
    if not await InventoryService(db).delete(item_id, user.id):
        raise NotFoundError("Inventory item not found")
