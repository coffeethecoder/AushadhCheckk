"""Medicine ORM model."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.batch import Batch


class Medicine(Base, TimestampMixin):
    """Registered medicines and pharmaceutical formulations."""

    __tablename__ = "medicines"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    brand_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    generic_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    composition: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    dosage_form: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    strength: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # Relationships
    batches: Mapped[list["Batch"]] = relationship(
        "Batch",
        back_populates="medicine",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Medicine(id={self.id}, brand_name='{self.brand_name}')>"
