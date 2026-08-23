"""Scan and batch verification API router."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.schemas.verification import (
    ManualScanRequest,
    VerificationRequest,
    VerificationResponse,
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
) -> VerificationResponse:
    """Perform deterministic verification on a manual batch number."""
    service = VerificationService(db)
    request = VerificationRequest(batch_number=payload.batch_number)
    return await service.verify(request)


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
) -> VerificationResponse:
    """Perform deterministic verification on user-confirmed packaging fields."""
    service = VerificationService(db)
    request = VerificationRequest(
        batch_number=payload.batch_number,
        drug_name=payload.drug_name,
        manufacturer=payload.manufacturer,
    )
    return await service.verify(request)


# ---------------------------------------------------------------------------
# KEEP THIS LAST. FastAPI matches routes in declaration order, so `/{scan_id}`
# swallows every literal path declared below it: `/scan/summary` and
# `/scan/history` currently reach this handler and fail as "summary" is not a
# UUID — a 422, not the 404 you would expect, which makes it look like a
# validation bug rather than a missing endpoint.
#
# Add `/summary`, `/history` and any other literal segment ABOVE this route.
# ---------------------------------------------------------------------------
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
) -> VerificationResponse:
    """Retrieve one previously recorded verification.

    A scan that does not exist — or, once auth lands, one belonging to another
    user — is a 404 rather than a 403. A 403 would confirm the resource exists
    (CLAUDE.md §3.2).
    """
    service = VerificationService(db)
    result = await service.get_scan(scan_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return result
