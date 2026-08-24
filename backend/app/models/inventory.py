"""Pharmacist stock inventory (P12-P15).

A pharmacy's own stock list, checked against the registry. This is the layer
that answers the question a pharmacist actually has — "is anything on my shelf
recalled?" — which the published PDFs cannot.

Every row belongs to exactly one account and every query filters by owner
(CLAUDE.md §3.2). A pharmacy's stock list is commercially sensitive on its own,
before anything about recalls enters into it.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.cdsco_alert import CDSCOAlert
    from app.models.user import User


class InventoryStatus(StrEnum):
    """What the registry says about one stocked batch.

    Mirrors the three verdict states (Invariant I2) in stock-list language, and
    keeps the same discipline: there is no "safe" or "clear" value.

    - `FLAGGED` — an exact batch match carrying a published alert.
    - `NO_ALERT_ON_RECORD` — searched, nothing published. Not a clean bill.
    - `UNVERIFIED` — never checked, or the batch could not be searched.
    """

    FLAGGED = "flagged"
    NO_ALERT_ON_RECORD = "no_alert_on_record"
    UNVERIFIED = "unverified"


class InventoryAction(StrEnum):
    """What the pharmacist has done about a flagged item (P15).

    Recorded, never advised. The app states the regulatory finding and the
    pharmacist decides — suggesting a course of action would be practice advice
    we are not qualified to give (Invariant I6).
    """

    NONE = "none"
    QUARANTINED = "quarantined"
    RETURNED = "returned"
    DISPOSED = "disposed"


class InventoryItem(Base, TimestampMixin):
    """One batch on a pharmacy's shelf."""

    __tablename__ = "inventory_items"
    __table_args__ = (
        # One row per batch per pharmacy. Re-importing the same CSV is a normal
        # thing to do and must update rather than duplicate — a stock list that
        # doubles on every import is one nobody will use twice.
        UniqueConstraint(
            "user_id", "batch_number", "drug_name", name="uq_inventory_owner_batch_drug"
        ),
        CheckConstraint(
            "status IN ('flagged', 'no_alert_on_record', 'unverified')",
            name="ck_inventory_items_status",
        ),
        CheckConstraint(
            "action IN ('none', 'quarantined', 'returned', 'disposed')",
            name="ck_inventory_items_action",
        ),
        # A negative quantity is a data-entry error, not a stock level.
        CheckConstraint("quantity >= 0", name="ck_inventory_items_quantity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    drug_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Stored normalised, so the registry lookup is an equality match rather than
    # a per-row normalisation across the whole table.
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    manufacturer: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=InventoryStatus.UNVERIFIED.value, index=True
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The registry record behind a flag. This is the alert id, which is what
    # `GET /batches/{id}` accepts, so the UI can link straight to the source
    # document (Invariant I7).
    matched_alert_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cdsco_alerts.id", ondelete="SET NULL"),
        nullable=True,
    )
    nsq_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    action: Mapped[str] = mapped_column(
        String(20), nullable=False, default=InventoryAction.NONE.value
    )

    owner: Mapped["User"] = relationship("User")
    matched_alert: Mapped[Optional["CDSCOAlert"]] = relationship("CDSCOAlert")

    def __repr__(self) -> str:
        return f"<InventoryItem(batch='{self.batch_number}', status='{self.status}')>"


# Applied when a check runs, so the mapping from verdict to stock status lives
# in one place. `not_in_registry` becomes UNVERIFIED rather than anything that
# reads as cleared: we could not search, so we know nothing (Invariant I2).
VERDICT_TO_STATUS: dict[str, InventoryStatus] = {
    "recalled": InventoryStatus.FLAGGED,
    "no_alert_on_record": InventoryStatus.NO_ALERT_ON_RECORD,
    "not_in_registry": InventoryStatus.UNVERIFIED,
}
