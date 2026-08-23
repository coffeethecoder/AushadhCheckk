"""Scan and batch verification API router."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, OptionalUser
from app.db import get_db
from app.schemas.verification import (
    ManualScanRequest,
    ScanHistoryResults,
    ScanSummary,
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
    VerifyScanRequest,
)
from app.services.verification_service import VerificationService

router = APIRouter(prefix="/scan", tags=["scan"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post(
    "/manual",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify batch number manually",
    description="Deterministic verification of a manually entered batch number against the CDSCO registry.",
)
async def verify_manual(
    payload: ManualScanRequest,
    db: DbSession,
    user: OptionalUser,
) -> VerificationResponse:
    """Perform deterministic verification on a manual batch number."""
    service = VerificationService(db)
    request = VerificationRequest(batch_number=payload.batch_number)
    return await service.verify(request, user_id=user.id if user else None)


@router.post(
    "/verify",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify user-confirmed packaging scan",
    description="Deterministic verification of confirmed packaging fields against the CDSCO registry (Invariant I1).",
)
async def verify_scan(
    payload: VerifyScanRequest,
    db: DbSession,
    user: OptionalUser,
) -> VerificationResponse:
    """Perform deterministic verification on user-confirmed packaging fields."""
    service = VerificationService(db)
    request = VerificationRequest(
        batch_number=payload.batch_number,
        drug_name=payload.drug_name,
        manufacturer=payload.manufacturer,
    )
    return await service.verify(request, user_id=user.id if user else None)


@router.get(
    "/summary",
    response_model=ScanSummary,
    summary="Owner-scoped dashboard counts",
)
async def summary(user: CurrentUser, db: DbSession) -> ScanSummary:
    """Counts for the patient dashboard, scoped to the signed-in user.

    Deliberately has no "safe" total: adding `no_alert_on_record` into something
    reassuring would break Invariant I2 by arithmetic.
    """
    return await VerificationService(db).summary(user.id)


@router.get(
    "/history",
    response_model=ScanHistoryResults,
    summary="The user's own scan history",
)
async def history(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    verdict: VerificationVerdict | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ScanHistoryResults:
    """Paginated scan history, newest first.

    Owner-filtered inside the query (§3.2) — there is no code path that reads
    another user's scans and then discards them.
    """
    return await VerificationService(db).history(
        user.id,
        q=q,
        verdict=verdict.value if verdict else None,
        date_from=date_from,
        date_to=date_to,
        page=page,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# KEEP THE `/{scan_id}` ROUTES LAST. FastAPI matches in declaration order, so a
# literal segment declared below `/{scan_id}` is unreachable: it lands on the
# parameterised handler and fails as "summary" is not a UUID — a 422 rather than
# the 404 you would expect, which reads as a validation bug rather than a
# missing endpoint. Add new literal paths ABOVE this line.
# ---------------------------------------------------------------------------
@router.delete(
    "/{scan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of your own scans",
)
async def delete_scan(scan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Delete a scan from the user's history (P8).

    Someone else's scan is a 404, not a 403: a 403 confirms the resource exists
    (§3.2). The owner predicate is part of the DELETE statement itself.
    """
    if not await VerificationService(db).delete_scan(scan_id, user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")


@router.get(
    "/{scan_id}",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch a past verification result",
    description="Returns the verdict originally served for this scan. Never recomputed.",
)
async def get_scan(
    scan_id: uuid.UUID,
    db: DbSession,
    user: OptionalUser,
) -> VerificationResponse:
    """Retrieve one previously recorded verification.

    A scan that does not exist, or one belonging to another user, is a 404
    rather than a 403 — a 403 would confirm the resource exists (§3.2). The
    owner predicate is part of the same query.
    """
    service = VerificationService(db)
    result = await service.get_scan(scan_id, user_id=user.id if user else None)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return result
