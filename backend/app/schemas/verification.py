"""Pydantic schemas for batch verification and CDSCO recall lookup with camelCase aliases."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class VerificationVerdict(StrEnum):
    """Deterministic verification verdict states."""

    RECALLED = "RECALLED"
    NO_RECALL_FOUND = "NO_RECALL_FOUND"
    UNVERIFIED = "UNVERIFIED"
    INVALID_INPUT = "INVALID_INPUT"


class CamelModel(BaseModel):
    """Base Pydantic model with automatic camelCase alias generation and population by name."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class SourceDetail(CamelModel):
    """Source publication metadata."""

    id: uuid.UUID
    authority: str
    document_name: str
    pdf_url: str | None = None
    filename: str | None = None
    file_hash: str | None = None
    month_year: str | None = None


class AlertDetail(CamelModel):
    """Detailed CDSCO recall alert information."""

    id: uuid.UUID
    drug_name_reported: str
    manufacturer_reported: str
    nsq_reason: str
    testing_lab: str | None = None
    alert_date: date
    source_page: int | None = None
    source_reference: str | None = None
    source: SourceDetail | None = None


class BatchDetail(CamelModel):
    """Details of the matched manufactured batch."""

    id: uuid.UUID
    batch_number: str
    brand_name: str
    generic_name: str | None = None
    composition: str | None = None
    manufacturer_name: str
    manufacturing_date: date | None = None
    expiry_date: date | None = None


class ManualScanRequest(CamelModel):
    """Request payload for manual batch number verification."""

    batch_number: str = Field(..., description="Batch number to verify")


class VerifyScanRequest(CamelModel):
    """Request payload for user-confirmed scan verification."""

    scan_id: str | None = Field(default=None, description="Optional scan UUID")
    batch_number: str = Field(..., description="Confirmed batch number")
    drug_name: str | None = Field(default=None, description="Confirmed drug or brand name")
    manufacturer: str | None = Field(default=None, description="Confirmed manufacturer name")
    mfg_date: str | None = Field(default=None, description="Confirmed manufacturing date string")
    exp_date: str | None = Field(default=None, description="Confirmed expiry date string")


class VerificationRequest(CamelModel):
    """Internal service request payload for deterministic batch verification."""

    batch_number: str = Field(
        ..., description="Batch number extracted from package or entered manually"
    )
    drug_name: str | None = Field(default=None, description="Optional brand or drug name")
    manufacturer: str | None = Field(default=None, description="Optional manufacturer name")
    ocr_confidence: float | None = Field(
        default=None, description="Optional OCR extraction confidence score"
    )


class VerificationResponse(CamelModel):
    """Deterministic verification outcome response."""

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
