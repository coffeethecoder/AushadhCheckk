"""Source document ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.cdsco_alert import CDSCOAlert


class Source(Base):
    """Regulatory publication sources (e.g. CDSCO monthly NSQ alerts)."""

    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    authority: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="CDSCO",
    )
    document_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    pdf_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    filename: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    file_hash: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )
    month_year: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="completed",
        nullable=False,
    )

    # Relationships
    alerts: Mapped[list["CDSCOAlert"]] = relationship(
        "CDSCOAlert",
        back_populates="source",
    )

    def __repr__(self) -> str:
        return f"<Source(id={self.id}, document_name='{self.document_name}')>"
