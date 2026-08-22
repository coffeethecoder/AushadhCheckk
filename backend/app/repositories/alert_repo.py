"""Repository for CDSCO Recall Alert entities."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdsco_alert import CDSCOAlert


class AlertRepository:
    """Data access layer for CDSCO NSQ alerts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, alert_id: uuid.UUID) -> CDSCOAlert | None:
        """Retrieve alert by primary key UUID."""
        stmt = select(CDSCOAlert).where(CDSCOAlert.id == alert_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_existing(
        self,
        batch_id: uuid.UUID,
        source_id: uuid.UUID,
        alert_date: date,
    ) -> CDSCOAlert | None:
        """Check if an alert already exists for a specific batch, source, and alert date."""
        stmt = select(CDSCOAlert).where(
            CDSCOAlert.batch_id == batch_id,
            CDSCOAlert.source_id == source_id,
            CDSCOAlert.alert_date == alert_date,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_alerts_for_batch(self, batch_id: uuid.UUID) -> list[CDSCOAlert]:
        """Retrieve all CDSCO alerts associated with a specific batch."""
        from sqlalchemy.orm import selectinload

        stmt = (
            select(CDSCOAlert)
            .options(selectinload(CDSCOAlert.source))
            .where(CDSCOAlert.batch_id == batch_id)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(
        self,
        batch_id: uuid.UUID,
        source_id: uuid.UUID,
        drug_name_reported: str,
        manufacturer_reported: str,
        nsq_reason: str,
        alert_date: date,
        testing_lab: str | None = None,
        source_page: int | None = None,
        source_reference: str | None = None,
    ) -> CDSCOAlert:
        """Create and persist a new CDSCO Alert record."""
        alert = CDSCOAlert(
            batch_id=batch_id,
            source_id=source_id,
            drug_name_reported=drug_name_reported.strip(),
            manufacturer_reported=manufacturer_reported.strip(),
            nsq_reason=nsq_reason.strip(),
            alert_date=alert_date,
            testing_lab=testing_lab.strip() if testing_lab else None,
            source_page=source_page,
            source_reference=source_reference.strip() if source_reference else None,
        )
        self.session.add(alert)
        await self.session.flush()
        return alert

    async def get_or_create(
        self,
        batch_id: uuid.UUID,
        source_id: uuid.UUID,
        drug_name_reported: str,
        manufacturer_reported: str,
        nsq_reason: str,
        alert_date: date,
        testing_lab: str | None = None,
        source_page: int | None = None,
        source_reference: str | None = None,
    ) -> tuple[CDSCOAlert, bool]:
        """Get existing alert by (batch_id, source_id, alert_date) or create a new one.

        Returns:
            tuple[CDSCOAlert, bool]: (instance, was_created)
        """
        existing = await self.find_existing(
            batch_id=batch_id,
            source_id=source_id,
            alert_date=alert_date,
        )
        if existing:
            return existing, False

        created = await self.create(
            batch_id=batch_id,
            source_id=source_id,
            drug_name_reported=drug_name_reported,
            manufacturer_reported=manufacturer_reported,
            nsq_reason=nsq_reason,
            alert_date=alert_date,
            testing_lab=testing_lab,
            source_page=source_page,
            source_reference=source_reference,
        )
        return created, True
