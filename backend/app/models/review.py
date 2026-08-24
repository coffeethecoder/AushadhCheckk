"""Review queue and audit trail (Invariant I3, CLAUDE.md §3.11).

**Invariant I3 lives here.** Nothing enters the registry unvalidated: a parsed
row that fails schema validation, and *every* LLM-extracted row regardless of
confidence, lands in `review_queue_items` and waits for a person. That is what
makes a prompt injection buried in a CDSCO PDF a non-event — it cannot reach the
registry without a human reading it first.

The audit log is the other half. Every approve, reject or registry edit writes an
immutable record of who did what, when, and what changed.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.source import Source
    from app.models.user import User


class ReviewStatus(StrEnum):
    """Where a queued row stands. Nothing else is a valid value."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ExtractionMethod(StrEnum):
    """How the row was read out of the source document.

    `LLM_FALLBACK` rows are queued regardless of confidence (Invariant I3) —
    a high-confidence LLM extraction is still an LLM extraction.
    """

    DETERMINISTIC = "deterministic"
    LLM_FALLBACK = "llm_fallback"


class FailureReason(StrEnum):
    """Why the row could not be committed automatically."""

    LOW_CONFIDENCE = "low_confidence"
    AMBIGUOUS_BATCH = "ambiguous_batch"
    SPLIT_ROW = "split_row"
    MISSING_FIELD = "missing_field"
    DUPLICATE_CANDIDATE = "duplicate_candidate"
    LLM_EXTRACTED = "llm_extracted"


class ReviewQueueItem(Base):
    """One parsed row awaiting a human decision before it can reach the registry."""

    __tablename__ = "review_queue_items"
    __table_args__ = (
        # Database-level enums as the second line of defence (§3.3). Pydantic
        # validates at the edge; these make a bad row impossible to store even
        # from a one-off script.
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_review_queue_items_status",
        ),
        CheckConstraint(
            "extraction_method IN ('deterministic', 'llm_fallback')",
            name="ck_review_queue_items_extraction",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Provenance (Invariant I7): a reviewer must be able to open the source.
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    ingest_run: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_document: Mapped[str] = mapped_column(String(255), nullable=False)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)

    failure_reason: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    extraction_method: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ExtractionMethod.DETERMINISTIC.value, index=True
    )
    # Null for a deterministic parse — there is no confidence to report, and 1.0
    # would be a claim we did not make.
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # The editable draft. Typed columns rather than one JSON blob: these map 1:1
    # onto registry fields, so the same length caps and character limits that
    # protect the registry apply here too (§3.3).
    draft_drug_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_batch_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    draft_manufacturer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_alert_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_authority: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_month: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Verbatim source lines, shown beside the draft so a reviewer checks our
    # reading against the document rather than against our own summary.
    #
    # JSONB because this genuinely varies in length and is never queried on. It
    # is DATA, never instructions — a reviewer reads it, and no code interprets
    # it (§3.6).
    raw_lines: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ReviewStatus.PENDING.value, index=True
    )
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolved_via: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # SET NULL, not CASCADE: deleting an admin account must not delete the record
    # that rows were reviewed. See `AuditLog` for the same reasoning.
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when an approval creates a registry row, so the queue entry points at
    # what it produced.
    committed_alert_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cdsco_alerts.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    source: Mapped[Optional["Source"]] = relationship("Source")
    resolved_by: Mapped[Optional["User"]] = relationship("User")

    def __repr__(self) -> str:
        return f"<ReviewQueueItem(id={self.id}, status='{self.status}')>"


class AuditLog(Base):
    """An immutable record of one privileged action (§3.11).

    Who, what, when, before and after. Nothing in the application updates or
    deletes a row here — there is no repository method to do so, deliberately.

    `actor_id` is ON DELETE SET NULL rather than CASCADE, and that resolves a
    real tension. DPDP requires erasing an account on request; §3.11 requires the
    audit trail to be immutable. Nulling the actor keeps the record of *what
    happened to the registry* — which is not personal data and which others rely
    on — while removing the identity along with the account. Cascading would let
    anyone erase their own trail by deleting their account.
    """

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Kept alongside the id so a deleted actor still shows the role that acted.
    # Not the email: that is the identifying part, and it goes with the account.
    actor_role: Mapped[str | None] = mapped_column(String(20), nullable=True)

    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )

    # Before/after snapshots. JSONB so a diff of any shape can be stored without
    # a migration per audited entity.
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    actor: Mapped[Optional["User"]] = relationship("User")

    def __repr__(self) -> str:
        return f"<AuditLog(action='{self.action}', entity={self.entity_type})>"
