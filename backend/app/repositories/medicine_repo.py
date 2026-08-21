"""Repository for Medicine entity operations."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import normalize_drug_name
from app.models.medicine import Medicine


class MedicineRepository:
    """Data access layer for medicines."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, medicine_id: uuid.UUID) -> Medicine | None:
        """Retrieve medicine by primary key UUID."""
        stmt = select(Medicine).where(Medicine.id == medicine_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_by_name(self, brand_name: str) -> Medicine | None:
        """Find medicine by normalized brand name (case-insensitive)."""
        normalized = normalize_drug_name(brand_name)
        if not normalized:
            return None
        stmt = select(Medicine).where(func.upper(Medicine.brand_name) == normalized)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def create(
        self,
        brand_name: str,
        generic_name: str | None = None,
        composition: str | None = None,
        dosage_form: str | None = None,
        strength: str | None = None,
    ) -> Medicine:
        """Create and persist a new Medicine record."""
        medicine = Medicine(
            brand_name=normalize_drug_name(brand_name),
            generic_name=generic_name.strip() if generic_name else None,
            composition=composition.strip() if composition else None,
            dosage_form=dosage_form.strip() if dosage_form else None,
            strength=strength.strip() if strength else None,
        )
        self.session.add(medicine)
        await self.session.flush()
        return medicine

    async def get_or_create(
        self,
        brand_name: str,
        generic_name: str | None = None,
        composition: str | None = None,
        dosage_form: str | None = None,
        strength: str | None = None,
    ) -> tuple[Medicine, bool]:
        """Get existing medicine by brand name or create a new one.

        Returns:
            tuple[Medicine, bool]: (instance, was_created)
        """
        existing = await self.find_by_name(brand_name)
        if existing:
            return existing, False

        created = await self.create(
            brand_name=brand_name,
            generic_name=generic_name,
            composition=composition,
            dosage_form=dosage_form,
            strength=strength,
        )
        return created, True
