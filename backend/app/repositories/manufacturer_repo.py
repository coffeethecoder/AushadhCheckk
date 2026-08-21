"""Repository for Manufacturer entity operations."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import normalize_manufacturer_name
from app.models.manufacturer import Manufacturer


class ManufacturerRepository:
    """Data access layer for pharmaceutical manufacturers."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, manufacturer_id: uuid.UUID) -> Manufacturer | None:
        """Retrieve manufacturer by primary key UUID."""
        stmt = select(Manufacturer).where(Manufacturer.id == manufacturer_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_by_name(self, name: str) -> Manufacturer | None:
        """Find manufacturer by normalized name (case-insensitive)."""
        normalized = normalize_manufacturer_name(name)
        if not normalized:
            return None
        stmt = select(Manufacturer).where(func.upper(Manufacturer.name) == normalized)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def create(
        self,
        name: str,
        license_no: str | None = None,
        state: str | None = None,
        address: str | None = None,
    ) -> Manufacturer:
        """Create and persist a new Manufacturer record."""
        mfg = Manufacturer(
            name=normalize_manufacturer_name(name),
            license_no=license_no.strip() if license_no else None,
            state=state.strip() if state else None,
            address=address.strip() if address else None,
        )
        self.session.add(mfg)
        await self.session.flush()
        return mfg

    async def get_or_create(
        self,
        name: str,
        license_no: str | None = None,
        state: str | None = None,
        address: str | None = None,
    ) -> tuple[Manufacturer, bool]:
        """Get existing manufacturer by name or create a new one.

        Returns:
            tuple[Manufacturer, bool]: (instance, was_created)
        """
        existing = await self.find_by_name(name)
        if existing:
            return existing, False

        created = await self.create(
            name=name,
            license_no=license_no,
            state=state,
            address=address,
        )
        return created, True
