"""Pydantic schemas for pharmacist stock (P12-P15)."""

import uuid
from datetime import date, datetime

from pydantic import Field

from app.models.inventory import InventoryAction, InventoryStatus
from app.schemas.verification import CamelModel, VerificationVerdict

DRUG_MAX = 255
BATCH_MAX = 100
NAME_MAX = 255
# A shelf holds stock, not an integer overflow. Bounded so a typo cannot become
# a number the UI renders as a scary total.
MAX_QUANTITY = 1_000_000


class InventoryItemOut(CamelModel):
    """One stocked batch, as the frontend's `InventoryItem`."""

    id: uuid.UUID
    drug_name: str
    batch_number: str
    manufacturer: str
    quantity: int
    expiry_date: date | None = None
    status: InventoryStatus
    last_checked_at: datetime | None = None
    # The registry record behind a flag — the id `GET /batches/{id}` accepts, so
    # the UI links straight to the source document (Invariant I7).
    batch_id: uuid.UUID | None = None
    nsq_reason: str | None = None
    action: InventoryAction = InventoryAction.NONE


class InventoryResults(CamelModel):
    """A page of the pharmacy's own stock."""

    results: list[InventoryItemOut]
    total: int
    page: int
    limit: int


class NewInventoryItem(CamelModel):
    """Add one item to stock."""

    drug_name: str = Field(min_length=1, max_length=DRUG_MAX)
    batch_number: str = Field(min_length=1, max_length=BATCH_MAX)
    manufacturer: str = Field(min_length=1, max_length=NAME_MAX)
    quantity: int = Field(default=0, ge=0, le=MAX_QUANTITY)
    expiry_date: date | None = None


class InventoryPatch(CamelModel):
    """Edit an item, record an action, or both.

    `action` is recorded, never suggested. The app states the regulatory finding
    and the pharmacist decides what to do with the stock — recommending disposal
    or return would be practice advice (Invariant I6).
    """

    drug_name: str | None = Field(default=None, min_length=1, max_length=DRUG_MAX)
    batch_number: str | None = Field(default=None, min_length=1, max_length=BATCH_MAX)
    manufacturer: str | None = Field(default=None, min_length=1, max_length=NAME_MAX)
    quantity: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    expiry_date: date | None = None
    action: InventoryAction | None = None


class CheckRequest(CamelModel):
    """Re-check specific items against the registry."""

    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class BulkRow(CamelModel):
    """One parsed CSV row, before it is checked (P14).

    `error` is set by the client-side parser for rows it could not use; those are
    rejected here rather than silently checked, because a row we cannot read is
    not a row we can report on.
    """

    row_number: int = Field(ge=0)
    batch_number: str = Field(max_length=BATCH_MAX)
    drug_name: str | None = Field(default=None, max_length=DRUG_MAX)
    manufacturer: str | None = Field(default=None, max_length=NAME_MAX)
    quantity: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    error: str | None = Field(default=None, max_length=255)


class BulkCheckRequest(CamelModel):
    """A parsed CSV, ready to check. Deliberately does not write to stock."""

    rows: list[BulkRow] = Field(min_length=1, max_length=500)


class BulkCheckResult(CamelModel):
    """Outcome for one row after the registry lookup (P14).

    Carries the verdict in its own vocabulary — `recalled`,
    `no_alert_on_record`, `not_in_registry` — because this screen shows the
    result of a check, not a stock status (Invariant I2).
    """

    row_number: int
    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    quantity: int | None = None
    verdict: VerificationVerdict
    batch_id: uuid.UUID | None = None
    nsq_reason: str | None = None


class BulkImportRequest(CamelModel):
    """Import already-checked rows into stock (P14, final step)."""

    rows: list[BulkCheckResult] = Field(min_length=1, max_length=500)


class BulkImportResult(CamelModel):
    """How many rows were written."""

    imported: int = 0


class PharmacySummary(CamelModel):
    """Top-line counts for the pharmacist dashboard (P12).

    Note what is absent: no "clear" or "safe" total. `no_alert_on_record` is not
    reported as a reassuring number, for the same reason it is not green
    anywhere else (Invariant I2).
    """

    total_items: int = 0
    flagged: int = 0
    unverified: int = 0
    last_full_check_at: datetime | None = None
    registry_updated_at: datetime | None = None
