"""Backward-channel ORM models: batch monitoring and the alerts it produces.

This is the differentiator (CLAUDE.md §1). CDSCO publishes an alert weeks or
months after a person has already bought and started a course of medicine, and
today nothing tells them. Every scan by a signed-in user registers that batch
here, and every ingest re-checks the registrations against newly published
alerts.

Two tables because the two facts have different lifetimes: an enrolment is a
standing interest in a batch number, while an alert is a single event delivered
once. Collapsing them would make "notify again when a second alert lands on the
same batch" impossible to express.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.cdsco_alert import CDSCOAlert
    from app.models.user import User


class MonitoredBatch(Base):
    """A user's standing interest in one batch number.

    Keyed on the **normalised batch number**, not on a `batches.id`, and that is
    the whole point: the batch a user most needs watched is usually one the
    registry has never heard of. A foreign key to `batches` could only enrol
    batches that are already flagged, which is precisely the case where the
    backward channel is not needed.
    """

    __tablename__ = "monitored_batches"
    __table_args__ = (
        # One enrolment per user per batch. Re-scanning the same strip is a
        # normal thing to do and must not stack duplicate notifications.
        UniqueConstraint("user_id", "batch_number", name="uq_monitored_batches_user_batch"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The scan that created this enrolment.
    #
    # ON DELETE CASCADE is deliberate and has a visible consequence: deleting a
    # scan from history also ends monitoring for that batch, and takes its
    # delivered alerts with it. Keeping a derived record that names the same
    # batch would defeat the deletion the user just asked for (§3.9). The UI
    # must say so at the point of deletion rather than letting it surprise
    # someone later.
    scan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("verification_logs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Normalised at write time so the ingest sweep is an equality match rather
    # than a per-row normalisation over the whole table.
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    # Carried for display in the alerts inbox: the alert needs to say which
    # medicine it is about, and the published alert's own drug name is what
    # CDSCO wrote, not what the user scanned.
    drug_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship("User")
    alerts: Mapped[list["UserAlert"]] = relationship(
        "UserAlert",
        back_populates="monitored_batch",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<MonitoredBatch(id={self.id}, batch='{self.batch_number}')>"


class UserAlert(Base):
    """One delivered notification: a monitored batch was later flagged.

    Rows are created only by the ingest sweep, never by a request handler. The
    unique constraint on (user_id, alert_id) is what makes the sweep safe to
    re-run — a repeated ingest of the same document notifies nobody twice.
    """

    __tablename__ = "user_alerts"
    __table_args__ = (UniqueConstraint("user_id", "alert_id", name="uq_user_alerts_user_alert"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    monitored_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("monitored_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The published alert that matched. This is also the id the UI links to as
    # `/batch/{id}` — `BatchRecordOut.id` is the alert id, so the notification
    # can open the full registry record with its provenance (Invariant I7).
    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cdsco_alerts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # SET NULL rather than CASCADE: the scan row may be gone while the enrolment
    # that outlived it still holds the alert. In practice the CASCADE on
    # `monitored_batches.scan_id` gets there first; this is the safety net.
    scan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("verification_logs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    notified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Dismissing hides the alert without deleting it. We keep the row so the
    # same published alert is not re-delivered by the next sweep.
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    monitored_batch: Mapped["MonitoredBatch"] = relationship(
        "MonitoredBatch", back_populates="alerts"
    )
    alert: Mapped[Optional["CDSCOAlert"]] = relationship("CDSCOAlert")

    def __repr__(self) -> str:
        return f"<UserAlert(id={self.id}, read={self.read_at is not None})>"
