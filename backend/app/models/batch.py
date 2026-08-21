"""Batch ORM model."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.cdsco_alert import CDSCOAlert
    from app.models.manufacturer import Manufacturer
    from app.models.medicine import Medicine
    from app.models.verification_log import VerificationLog


class Batch(Base, TimestampMixin):
    """Physical manufactured batch instances linking medicine and manufacturer."""

    __tablename__ = "batches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    batch_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    medicine_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("medicines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    manufacturer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("manufacturers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    manufacturing_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )
    expiry_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "batch_number",
            "medicine_id",
            "manufacturer_id",
            name="uq_batch_medicine_manufacturer",
        ),
    )

    # Relationships
    medicine: Mapped["Medicine"] = relationship(
        "Medicine",
        back_populates="batches",
    )
    manufacturer: Mapped["Manufacturer"] = relationship(
        "Manufacturer",
        back_populates="batches",
    )
    cdsco_alerts: Mapped[list["CDSCOAlert"]] = relationship(
        "CDSCOAlert",
        back_populates="batch",
        cascade="all, delete-orphan",
    )
    verification_logs: Mapped[list["VerificationLog"]] = relationship(
        "VerificationLog",
        back_populates="matched_batch",
    )

    def __repr__(self) -> str:
        return f"<Batch(id={self.id}, batch_number='{self.batch_number}')>"
