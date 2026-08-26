"""Pydantic schemas for batch verification and CDSCO recall lookup with camelCase aliases."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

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


class ProfileAlert(CamelModel):
    """One prior alert in a manufacturer or drug history.

    `batch_id` is the registry record id, so the UI can link straight to
    `/batch/{id}` — the same id `GET /batches/{id}` accepts.
    """

    batch_id: uuid.UUID
    date: datetime
    drug: str
    reason: str


class ManufacturerProfile(CamelModel):
    """Zone 2 — a manufacturer's published alert history.

    Invariant I2a: counts and dates only. Never a risk score, rating or letter
    grade — that is an assertion about a named company we cannot defend from
    incomplete data, and it invites a legal question we do not want. Present the
    facts and let the pharmacist judge.

    `alert_count: 0` is a valid and useful answer, stated explicitly rather than
    hiding the zone.
    """

    canonical_name: str
    alert_count: int
    period_months: int
    drugs_affected: int
    alerts: list[ProfileAlert] = Field(default_factory=list)
    # Stated explicitly so the count cannot be misread as all-time.
    covered_from: datetime
    covered_to: datetime


class DrugProfile(CamelModel):
    """Zone 3 — recurring quality patterns for one molecule.

    Counts only, no score (Invariant I2a).
    """

    canonical_name: str
    alert_count: int
    manufacturer_count: int
    most_common_reason: str | None = None
    reason_distribution: dict[str, int] = Field(default_factory=dict)
    since: datetime


class Coverage(CamelModel):
    """What the search actually covered — Zone 1's quantified line."""

    total_batch_records: int
    total_alerts_ingested: int
    last_ingest_date: datetime | None = None
    earliest_alert_date: datetime | None = None
    monitored_batch_count: int = 0


class PackagingCheck(CamelModel):
    """One observation about the packaging (Invariant I5).

    An OBSERVATION, never a verdict. `outcome` is deliberately
    `consistent` / `outside_tolerance` / `not_assessed` — never "genuine",
    "counterfeit", "pass" or "fail". We do not have the labelled data to justify
    a counterfeit claim, and asserting one about a named manufacturer is
    indefensible both technically and legally.
    """

    id: str
    label: str
    outcome: Literal["consistent", "outside_tolerance", "not_assessed"]
    confidence: float | None = None
    note: str | None = None
    # Translation handles for the two strings above. The UI is available in
    # English, Hindi and Marathi; these are written here, so without a key to
    # look up, a Hindi user reads an English panel. The English `label`/`note`
    # stay populated as the fallback — for a stored check written before a key
    # existed, and for any consumer that is not our frontend.
    note_key: str | None = None
    note_params: dict[str, str] | None = None


class PackagingEvidence(CamelModel):
    """Measurements taken from the photo, carried between the two scan steps.

    NUMBERS, NEVER CONCLUSIONS. The photo exists only at `/scan/image` and the
    confirmed fields only at `/scan/verify`, so these travel back through the
    client in between — the same route `raw_text` already takes.

    Passing measurements rather than finished observations is the point. A
    client that could round-trip a completed "consistent" check could mint a
    clean packaging panel, screenshot it, and present it as our assessment of a
    strip it never photographed. Zone 4 carries our name and our numbers, which
    is exactly what makes a forged one worth having. With measurements, the
    backend applies its own thresholds and writes every word the user reads, so
    tampering can only make the reading worse or unusable — never cleaner.

    Bounded on every field: this arrives from a client and is hostile until
    proven otherwise (§3.3).
    """

    # Standard deviation of text-baseline angles across the label, in degrees.
    # None when too few lines were legible to compare.
    skew_spread_degrees: float | None = Field(default=None, ge=0.0, le=90.0)
    lines_measured: int = Field(default=0, ge=0, le=500)

    # Fraction of a reference logo's keypoints that matched on the strip, the
    # brand whose crop produced it, and how many crops we hold. All null when
    # we have no reference for the maker — which is most of them, and says
    # nothing about the strip.
    logo_match_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    logo_brand: str | None = Field(default=None, max_length=64)
    references_available: int = Field(default=0, ge=0, le=10_000)


class PackagingAnalysis(CamelModel):
    """Zone 4 — what was examined on the strip, and what was seen.

    `model_accuracy` and `test_set_size` are quoted inline in the UI, so they
    are real measured numbers or null, never a placeholder. Both are null for
    the deterministic text checks: no model is involved, so there is nothing to
    measure an accuracy against, and inventing one would be worse than a blank.
    """

    checks: list[PackagingCheck] = Field(default_factory=list)
    model_accuracy: float | None = None
    test_set_size: int | None = None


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
    mfg_date: str | None = Field(
        default=None, description="Confirmed manufacturing date string"
    )
    exp_date: str | None = Field(
        default=None, description="Confirmed expiry date string"
    )
    # Verbatim OCR lines from `/scan/image`, passed back so the packaging checks
    # can read what was printed rather than only the corrected fields. Absent for
    # manual entry, which is what makes `packaging` null there.
    #
    # Text from a photo we did not author: it is DATA. Matched against patterns,
    # never interpreted, executed, or placed in a prompt (§3.6).
    raw_text: list[str] | None = Field(default=None, max_length=80)
    packaging_evidence: PackagingEvidence | None = None


class VerificationRequest(CamelModel):
    """Internal service request payload for deterministic batch verification."""

    batch_number: str = Field(
        ..., description="Batch number extracted from package or entered manually"
    )
    drug_name: str | None = Field(
        default=None, description="Optional brand or drug name"
    )
    manufacturer: str | None = Field(
        default=None, description="Optional manufacturer name"
    )
    ocr_confidence: float | None = Field(
        default=None, description="Optional OCR extraction confidence score"
    )
    # Photo-only. Their absence is what makes `packaging` null for a manual
    # entry — there is no packaging to examine (Zone 4, Invariant I5).
    mfg_date: str | None = Field(
        default=None, description="Confirmed manufacturing date"
    )
    exp_date: str | None = Field(default=None, description="Confirmed expiry date")
    raw_text: list[str] | None = Field(default=None, description="Verbatim OCR lines")
    packaging_evidence: PackagingEvidence | None = None


class TextRegion(CamelModel):
    """Where a field was read from, normalised 0-1 against the image's own
    dimensions so it survives any display scaling."""

    x: float
    y: float
    width: float
    height: float


class ExtractedFieldsOut(CamelModel):
    """OCR output for the user to confirm (P6).

    Invariant I4: this endpoint does NOT verify. We never check machine-read
    text against the registry — the user confirms it first, and `/scan/verify`
    takes only confirmed fields.

    Every field is nullable: OCR failing to find a batch number is an ordinary
    outcome, not an error.
    """

    scan_id: str
    batch_number: str | None = None
    drug_name: str | None = None
    manufacturer: str | None = None
    mfg_date: str | None = None
    exp_date: str | None = None
    # Per-field, 0-1. P6 marks the weak ones and focuses them first, so this is
    # not decorative.
    confidence: dict[str, float] = Field(default_factory=dict)
    regions: dict[str, TextRegion] = Field(default_factory=dict)
    image_url: str | None = None
    raw_text: list[str] = Field(default_factory=list)
    # Measurements for the Zone 4 checks, returned so the confirm step can hand
    # them to `/scan/verify` — the photo does not survive past this endpoint.
    packaging_evidence: PackagingEvidence | None = None


# Alias for backward compatibility
ExtractedFieldsResponse = ExtractedFieldsOut


class ScanHistoryItem(CamelModel):
    """One row in the user's scan history (P8)."""

    id: uuid.UUID
    verdict: VerificationVerdict
    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    verified_at: datetime


class ScanHistoryResults(CamelModel):
    """A page of scan history, newest first."""

    results: list[ScanHistoryItem] = Field(default_factory=list)
    total: int
    page: int
    limit: int


class ScanSummary(CamelModel):
    """Owner-scoped counts for the patient dashboard.

    Deliberately no "safe" count. Totalling `no_alert_on_record` into something
    reassuring is Invariant I2 broken by arithmetic — the tile is labelled for
    what it is, a count of searches that found no published alert.
    """

    total_scans: int = 0
    with_published_alert: int = 0
    no_alert_on_record: int = 0
    not_matched: int = 0
    monitored_batches: int = 0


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
    log_id: uuid.UUID | None = None

    # State A only.
    matched_record: BatchRecordOut | None = None
    plain_language_reason: str | None = None

    # State B only (zones 2-4). Null in states A and C.
    manufacturer_profile: ManufacturerProfile | None = None
    drug_profile: DrugProfile | None = None
    coverage: Coverage | None = None
    # Zone 4 stays None until the ML service exists. Returning a placeholder
    # accuracy would be worse than returning nothing (api-contract.md).
    # Null when no photo was submitted — a manual entry has no packaging to
    # examine, and an empty panel would imply we looked (contract, §packaging).
    packaging: PackagingAnalysis | None = None

    # Always present.
    monitoring: Monitoring = Field(default_factory=Monitoring)
