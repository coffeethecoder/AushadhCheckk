"""Verification Audit Log ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Float, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.batch import Batch


class VerificationLog(Base):
    """Immutable audit log for all verification queries and outcomes."""

    __tablename__ = "verification_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    batch_input: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    drug_input: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    manufacturer_input: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    ocr_confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    # Recorded at verification time so `GET /scan/{id}` can report the real
    # measurement instead of re-timing a replay. The "verified in 1.4s" line is
    # the evidence for the <2s claim, so it has to be the original number.
    latency_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    verdict: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    matched_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Nullable because a guest can scan without an account — that is a product
    # requirement, not an oversight (§3.9: guest scans are session-scoped and not
    # linked to a person). ON DELETE CASCADE so account deletion takes the scan
    # history with it, which DPDP requires.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    matched_batch: Mapped[Optional["Batch"]] = relationship(
        "Batch",
        back_populates="verification_logs",
    )

    def __repr__(self) -> str:
        return (
            f"<VerificationLog(id={self.id}, batch='{self.batch_input}', verdict='{self.verdict}')>"
        )
