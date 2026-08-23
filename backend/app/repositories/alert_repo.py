"""Repository for CDSCO Recall Alert entities."""

import uuid
from datetime import date
from typing import Any, ClassVar

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert


class AlertRepository:
    """Data access layer for CDSCO NSQ alerts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # Sort keys the client may ask for, mapped to hard-coded column objects.
    # An identifier cannot be parameterised, so a sort value from the client is
    # never allowed to reach SQL as a string (CLAUDE.md §3.3) — it is looked up
    # here or rejected. ORDER BY looking harmless is exactly how injection lands.
    _SORTS: ClassVar[dict[str, tuple[Any, ...]]] = {
        "published_desc": (CDSCOAlert.alert_date.desc(), CDSCOAlert.id.desc()),
        "published_asc": (CDSCOAlert.alert_date.asc(), CDSCOAlert.id.asc()),
    }

    # An unbounded LIMIT is a denial of service on its own, injection or not.
    MAX_LIMIT = 100

    async def count_all(self) -> int:
        """Total published alerts ingested, for the State B coverage line."""
        result = await self.session.execute(select(func.count()).select_from(CDSCOAlert))
        return int(result.scalar_one())

    def _filtered(
        self,
        q: str | None,
        manufacturer: str | None,
        reason: str | None,
        lab: str | None,
        date_from: date | None,
        date_to: date | None,
    ) -> Select[Any]:
        """Build the shared WHERE clause for search and its count.

        Every value goes in as a bound parameter — `ilike()` and `==` produce
        placeholders, never interpolated text.
        """
        stmt = select(CDSCOAlert).join(Batch, CDSCOAlert.batch_id == Batch.id)

        if q:
            term = f"%{q}%"
            stmt = stmt.where(
                or_(
                    CDSCOAlert.drug_name_reported.ilike(term),
                    CDSCOAlert.manufacturer_reported.ilike(term),
                    CDSCOAlert.nsq_reason.ilike(term),
                    Batch.batch_number.ilike(term),
                )
            )
        if manufacturer:
            stmt = stmt.where(CDSCOAlert.manufacturer_reported.ilike(f"%{manufacturer}%"))
        if reason:
            stmt = stmt.where(CDSCOAlert.nsq_reason.ilike(f"%{reason}%"))
        if lab:
            stmt = stmt.where(CDSCOAlert.testing_lab.ilike(f"%{lab}%"))
        if date_from:
            stmt = stmt.where(CDSCOAlert.alert_date >= date_from)
        if date_to:
            stmt = stmt.where(CDSCOAlert.alert_date <= date_to)

        return stmt

    async def search(
        self,
        *,
        q: str | None = None,
        manufacturer: str | None = None,
        reason: str | None = None,
        lab: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        sort: str = "published_desc",
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[CDSCOAlert], int]:
        """Full-text search over published alerts. Returns (page, total)."""
        from sqlalchemy.orm import selectinload

        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)
        order_by = self._SORTS.get(sort, self._SORTS["published_desc"])

        base = self._filtered(q, manufacturer, reason, lab, date_from, date_to)

        total_stmt = select(func.count()).select_from(base.subquery())
        total = int((await self.session.execute(total_stmt)).scalar_one())

        rows_stmt = (
            base.options(selectinload(CDSCOAlert.source), selectinload(CDSCOAlert.batch))
            .order_by(*order_by)
            .offset((page - 1) * limit)
            .limit(limit)
        )
        rows = list((await self.session.execute(rows_stmt)).scalars().all())
        return rows, total

    async def recent(self, limit: int = 5) -> list[CDSCOAlert]:
        """Most recently published alerts, newest first."""
        from sqlalchemy.orm import selectinload

        limit = min(max(1, limit), self.MAX_LIMIT)
        stmt = (
            select(CDSCOAlert)
            .options(selectinload(CDSCOAlert.source), selectinload(CDSCOAlert.batch))
            .order_by(*self._SORTS["published_desc"])
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_with_context(self, alert_id: uuid.UUID) -> CDSCOAlert | None:
        """One alert with its batch and source eagerly loaded, for P10."""
        from sqlalchemy.orm import selectinload

        stmt = (
            select(CDSCOAlert)
            .options(selectinload(CDSCOAlert.source), selectinload(CDSCOAlert.batch))
            .where(CDSCOAlert.id == alert_id)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def facets(self, limit_each: int = 200) -> dict[str, list[str]]:
        """Distinct manufacturers, reasons and labs actually present in the data."""

        async def _distinct(column: Any) -> list[str]:
            stmt = (
                select(column)
                .where(column.is_not(None))
                .distinct()
                .order_by(column)
                .limit(limit_each)
            )
            return [v for v in (await self.session.execute(stmt)).scalars().all() if v]

        return {
            "manufacturers": await _distinct(CDSCOAlert.manufacturer_reported),
            "reasons": await _distinct(CDSCOAlert.nsq_reason),
            "labs": await _distinct(CDSCOAlert.testing_lab),
        }

    async def earliest_alert_date(self) -> date | None:
        """Oldest published alert date, so coverage can state how far back we go."""
        result = await self.session.execute(select(func.min(CDSCOAlert.alert_date)))
        return result.scalar_one_or_none()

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
