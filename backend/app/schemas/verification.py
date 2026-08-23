"""Pydantic schemas for batch verification and CDSCO recall lookup with camelCase aliases."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class VerificationVerdict(StrEnum):
    """The three deterministic verdict states (Invariant I2).

    There is no fourth value and no boolean. `NO_ALERT_ON_RECORD` means we
    completed a search and found no published alert — it is never a statement
    that the medicine is safe, and must never be presented as one.

    Mapping from the registry lookup (Work Breakdown §444-445):
      - exact batch match carrying published alerts  -> RECALLED
      - no exact batch match, or a match with no alerts -> NO_ALERT_ON_RECORD
      - batch number empty or unparseable            -> NOT_IN_REGISTRY
    """

    RECALLED = "recalled"
    NO_ALERT_ON_RECORD = "no_alert_on_record"
    NOT_IN_REGISTRY = "not_in_registry"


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


class RecordSource(CamelModel):
    """Provenance for a registry record (Invariant I7).

    `pdf_url` and `page_number` are nullable because the current CDSCO feed is
    the portal's JSON endpoint, which carries no page-level citation. They must
    not be invented — a fabricated page number is worse than an absent one. The
    UI is expected to omit the "view source" link when `pdf_url` is null.
    """

    pdf_url: str | None = None
    page_number: int | None = None
    checksum: str | None = None
    ingested_at: datetime | None = None
    extraction_method: str = "deterministic"


class BatchRecordOut(CamelModel):
    """One published CDSCO NSQ alert, as the frontend's `BatchRecord`."""

    id: uuid.UUID
    drug_name: str
    batch_number: str
    manufacturer: str
    label_claim: str | None = None
    nsq_reason: str
    testing_lab: str | None = None
    alert_published_at: datetime
    source: RecordSource
    admin_verified: bool = False


class Coverage(CamelModel):
    """What the search actually covered — Zone 1's quantified line."""

    total_batch_records: int
    total_alerts_ingested: int
    last_ingest_date: datetime | None = None
    earliest_alert_date: datetime | None = None
    monitored_batch_count: int = 0


class Monitoring(CamelModel):
    """Backward-channel enrolment state. Always present in the response."""

    enrolled: bool = False
    monitored_batch_count: int = 0


# `verification_logs.batch_input` is String(100); anything longer is a database
# truncation error, so cap it at the edge instead (CLAUDE.md §3.3).
BATCH_NUMBER_MAX = 100
NAME_MAX = 255


class ManualScanRequest(CamelModel):
    """Request payload for manual batch number verification."""

    batch_number: str = Field(
        ..., max_length=BATCH_NUMBER_MAX, description="Batch number to verify"
    )


class VerifyScanRequest(CamelModel):
    """Request payload for user-confirmed scan verification."""

    scan_id: str | None = Field(default=None, description="Optional scan UUID")
    batch_number: str = Field(
        ..., max_length=BATCH_NUMBER_MAX, description="Confirmed batch number"
    )
    drug_name: str | None = Field(
        default=None, max_length=NAME_MAX, description="Confirmed drug or brand name"
    )
    manufacturer: str | None = Field(
        default=None, max_length=NAME_MAX, description="Confirmed manufacturer name"
    )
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
    """Deterministic verification outcome — the frontend's `VerificationResult`.

    One payload drives all three states of P7. When the verdict is
    `no_alert_on_record`, the State B fields come back in the *same* response so
    the <2s claim survives (Round2 §"Response shape change").

    Invariant I1: `verdict` is a deterministic registry lookup. Nothing in
    `packaging` may influence it — they are siblings, never inputs to each other.
    """

    id: uuid.UUID
    verdict: VerificationVerdict
    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    verified_at: datetime
    latency_ms: float
    registry_updated_at: datetime | None = None

    # State A only.
    matched_record: BatchRecordOut | None = None
    plain_language_reason: str | None = None

    # State B only (zones 2-4). Null in states A and C.
    manufacturer_profile: None = None
    drug_profile: None = None
    coverage: Coverage | None = None
    packaging: None = None

    # Always present.
    monitoring: Monitoring = Field(default_factory=Monitoring)
