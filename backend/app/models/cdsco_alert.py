"""CDSCO NSQ Recall Alert ORM model."""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.batch import Batch
    from app.models.source import Source


class CDSCOAlert(Base):
    """Official Not-of-Standard-Quality (NSQ) and recall alerts published by CDSCO."""

    __tablename__ = "cdsco_alerts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    drug_name_reported: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    manufacturer_reported: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    nsq_reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    testing_lab: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    alert_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    source_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    source_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    batch: Mapped["Batch"] = relationship(
        "Batch",
        back_populates="cdsco_alerts",
    )
    source: Mapped["Source"] = relationship(
        "Source",
        back_populates="alerts",
    )

    def __repr__(self) -> str:
        return (
            f"<CDSCOAlert(id={self.id}, drug='{self.drug_name_reported}', date={self.alert_date})>"
        )
