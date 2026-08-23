"""Repository for Batch entity operations."""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import normalize_batch_number
from app.models.batch import Batch


class BatchRepository:
    """Data access layer for manufactured batches."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def count_all(self) -> int:
        """Total batch records in the registry, for the State B coverage line."""
        result = await self.session.execute(select(func.count()).select_from(Batch))
        return int(result.scalar_one())

    async def get_by_id(self, batch_id: uuid.UUID) -> Batch | None:
        """Retrieve batch by primary key UUID."""
        stmt = select(Batch).where(Batch.id == batch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_by_unique(
        self,
        batch_number: str,
        medicine_id: uuid.UUID,
        manufacturer_id: uuid.UUID,
    ) -> Batch | None:
        """Find batch by composite uniqueness key (batch_number, medicine_id, manufacturer_id)."""
        norm_batch = normalize_batch_number(batch_number)
        if not norm_batch:
            return None
        stmt = select(Batch).where(
            Batch.batch_number == norm_batch,
            Batch.medicine_id == medicine_id,
            Batch.manufacturer_id == manufacturer_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_by_batch_number(self, batch_number: str) -> list[Batch]:
        """Find all batches matching normalized batch_number across all medicines/manufacturers."""
        from sqlalchemy.orm import selectinload

        norm_batch = normalize_batch_number(batch_number)
        if not norm_batch:
            return []
        stmt = (
            select(Batch)
            .options(
                selectinload(Batch.medicine),
                selectinload(Batch.manufacturer),
                selectinload(Batch.cdsco_alerts),
            )
            .where(Batch.batch_number == norm_batch)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(
        self,
        batch_number: str,
        medicine_id: uuid.UUID,
        manufacturer_id: uuid.UUID,
        manufacturing_date: date | None = None,
        expiry_date: date | None = None,
    ) -> Batch:
        """Create and persist a new Batch record."""
        norm_batch = normalize_batch_number(batch_number)
        batch = Batch(
            batch_number=norm_batch,
            medicine_id=medicine_id,
            manufacturer_id=manufacturer_id,
            manufacturing_date=manufacturing_date,
            expiry_date=expiry_date,
        )
        self.session.add(batch)
        await self.session.flush()
        return batch

    async def get_or_create(
        self,
        batch_number: str,
        medicine_id: uuid.UUID,
        manufacturer_id: uuid.UUID,
        manufacturing_date: date | None = None,
        expiry_date: date | None = None,
    ) -> tuple[Batch, bool]:
        """Get existing batch by composite key or create a new one.

        Returns:
            tuple[Batch, bool]: (instance, was_created)
        """
        existing = await self.find_by_unique(
            batch_number=batch_number,
            medicine_id=medicine_id,
            manufacturer_id=manufacturer_id,
        )
        if existing:
            return existing, False

        created = await self.create(
            batch_number=batch_number,
            medicine_id=medicine_id,
            manufacturer_id=manufacturer_id,
            manufacturing_date=manufacturing_date,
            expiry_date=expiry_date,
        )
        return created, True
