"""Pydantic schemas for batch verification and CDSCO recall lookup."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class VerificationVerdict(StrEnum):
    """Deterministic verification verdict states."""

    RECALLED = "RECALLED"
    NO_RECALL_FOUND = "NO_RECALL_FOUND"
    UNVERIFIED = "UNVERIFIED"
    INVALID_INPUT = "INVALID_INPUT"


class SourceDetail(BaseModel):
    """Source publication metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    authority: str
    document_name: str
    pdf_url: str | None = None
    filename: str | None = None
    file_hash: str | None = None
    month_year: str | None = None


class AlertDetail(BaseModel):
    """Detailed CDSCO recall alert information."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drug_name_reported: str
    manufacturer_reported: str
    nsq_reason: str
    testing_lab: str | None = None
    alert_date: date
    source_page: int | None = None
    source_reference: str | None = None
    source: SourceDetail | None = None


class BatchDetail(BaseModel):
    """Details of the matched manufactured batch."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_number: str
    brand_name: str
    generic_name: str | None = None
    composition: str | None = None
    manufacturer_name: str
    manufacturing_date: date | None = None
    expiry_date: date | None = None


class VerificationRequest(BaseModel):
    """Request payload for deterministic batch verification."""

    batch_number: str = Field(
        ..., description="Batch number extracted from package or entered manually"
    )
    drug_name: str | None = Field(default=None, description="Optional brand or drug name")
    manufacturer: str | None = Field(default=None, description="Optional manufacturer name")
    ocr_confidence: float | None = Field(
        default=None, description="Optional OCR extraction confidence score"
    )


class VerificationResponse(BaseModel):
    """Deterministic verification outcome response."""

    model_config = ConfigDict(from_attributes=True)

    verdict: VerificationVerdict
    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    batch: BatchDetail | None = None
    alerts: list[AlertDetail] = Field(default_factory=list)
    disclaimer: str | None = None
    verified_at: datetime
    latency_ms: float
    log_id: uuid.UUID | None = None
