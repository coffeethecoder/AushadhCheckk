"""Scan and batch verification API router."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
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
