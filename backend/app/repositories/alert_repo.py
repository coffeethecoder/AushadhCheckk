"""Repository for CDSCO Recall Alert entities."""

# Annotations are lazy so the `TYPE_CHECKING` import below actually works.
# Without it, `-> RecallAnalyticsResponse` is evaluated when this class is
# defined, the name is not there at runtime, and importing the app fails
# outright — which is what happened: every test errored at collection.
from __future__ import annotations

import re
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any, ClassVar

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.schemas.registry import RecallAnalyticsResponse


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
            # CDSCO stores the company name AND its full postal address in one
            # field, and the same company appears with different punctuation and
            # spelling between filings:
            #
            #   Argon Remedies Pvt Ltd, Sarvarkhera, Moradabad Road, ...
            #   Argon Remedies Pvt. Ltd., Sarverkhera, Moradabad Road, ...
            #   M/s.Argon Remedies Pvt. Ltd., Sarverkhera. Moradabad Road, ...
            #
            # So take the entity part (before the first comma) and compare with
            # all punctuation and spacing removed on BOTH sides. A plain
            # substring match fails here — "Pvt Ltd" does not occur in
            # "Pvt. Ltd." — which made the batch-detail page report a
            # manufacturer with 21 alerts as having none.
            # "M/s." (Messrs) is a courtesy prefix CDSCO applies inconsistently
            # to the same company. It is dropped only in that literal form — a
            # blanket "leading ms" strip would mangle real makers like MSN
            # Laboratories.
            entity = re.sub(r"^\s*M/s\.?\s*", "",
                            manufacturer.split(",")[0], flags=re.I)
            entity_key = re.sub(r"[^A-Za-z0-9]", "", entity).lower()
            if entity_key:
                stmt = stmt.where(
                    func.lower(
                        func.regexp_replace(
                            CDSCOAlert.manufacturer_reported, "[^a-zA-Z0-9]", "", "g"
                        )
                    ).like(f"%{entity_key}%")
                )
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
            base.options(selectinload(CDSCOAlert.source),
                         selectinload(CDSCOAlert.batch))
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

    async def recent_for_manufacturers(
        self, normalised_names: list[str], limit: int = 5
    ) -> list[CDSCOAlert]:
        """Newest alerts published against any of these manufacturers.

        Filtered in SQL rather than by scanning the recent feed in Python. The
        difference matters: scanning a fixed window means a pharmacy whose
        supplier was flagged *outside* that window is told there is nothing for
        their suppliers, which is absence being reported as reassurance — the
        exact failure Invariant I2 exists to prevent.

        Matched on the entity portion of the name, for the reason in
        `_entity_name`: CDSCO writes the maker and its full postal address in one
        field, and the address spelling drifts between filings.
        """
        from sqlalchemy.orm import selectinload

        if not normalised_names:
            return []
        limit = min(max(1, limit), self.MAX_LIMIT)

        entities = [name for name in normalised_names if name]
        stmt = (
            select(CDSCOAlert)
            .options(selectinload(CDSCOAlert.source), selectinload(CDSCOAlert.batch))
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .join(Manufacturer, Batch.manufacturer_id == Manufacturer.id)
            .where(
                self._entity_name(Manufacturer.name).in_(
                    [func.btrim(func.split_part(name, ",", 1))
                     for name in entities]
                )
            )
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

    @staticmethod
    def _entity_name(column: Any) -> Any:
        """The legal-entity part of a manufacturer string, without the address.

        CDSCO publishes the maker as one field containing name *and* full postal
        address, and the same company appears with different address spellings
        between filings:

            ARGON REMEDIES PVT. LTD., SARVERKHERA. MORADABAD ROAD, KASHIPUR...
            ARGON REMEDIES PVT. LTD., SARVERKHERA, MORADABAD ROAD, KASHIPUR...

        Matching the whole string means a user who types the company name alone
        matches nothing. Everything before the first comma is the entity, and it
        is stable across filings.
        """
        return func.btrim(func.split_part(column, ",", 1))

    async def manufacturer_is_known(self, normalised_name: str) -> bool:
        """Whether this manufacturer appears in the registry at all.

        The caller needs this to tell "known maker, no alerts" — a real and
        useful signal — from "we could not identify this maker", which is not a
        signal and must never be shown as a clean record.
        """
        stmt = select(Manufacturer.id).where(
            self._entity_name(Manufacturer.name) == self._entity_name(
                normalised_name)
        )
        return (await self.session.execute(stmt.limit(1))).first() is not None

    async def manufacturer_history(
        self,
        normalised_name: str,
        *,
        since: date,
        max_alerts: int = 6,
    ) -> tuple[int, int, list[CDSCOAlert]]:
        """Alerts published against one manufacturer since `since`.

        Matched through `manufacturers.name`, which ingestion stores normalised
        (uppercased, "M/s." stripped), rather than the raw `manufacturer_reported`
        text — and on the entity portion only, for the reason in `_entity_name`.

        Returns (alert_count, distinct_drugs, newest_alerts).
        """
        from sqlalchemy.orm import selectinload

        match = self._entity_name(
            Manufacturer.name) == self._entity_name(normalised_name)

        base = (
            select(CDSCOAlert)
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .join(Manufacturer, Batch.manufacturer_id == Manufacturer.id)
            .where(match, CDSCOAlert.alert_date >= since)
        )

        totals = await self.session.execute(
            select(
                func.count(CDSCOAlert.id),
                func.count(func.distinct(CDSCOAlert.drug_name_reported)),
            )
            .select_from(CDSCOAlert)
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .join(Manufacturer, Batch.manufacturer_id == Manufacturer.id)
            .where(match, CDSCOAlert.alert_date >= since)
        )
        alert_count, drugs_affected = totals.one()

        rows = await self.session.execute(
            base.options(selectinload(CDSCOAlert.batch))
            .order_by(CDSCOAlert.alert_date.desc(), CDSCOAlert.id.desc())
            .limit(max_alerts)
        )
        return int(alert_count), int(drugs_affected), list(rows.scalars().all())

    async def drug_is_known(self, normalised_brand: str) -> bool:
        """Whether this medicine appears in the registry at all.

        Same reasoning as `manufacturer_is_known`: an unrecognised medicine must
        not be reported as one with a clean history.
        """
        stmt = select(Medicine.id).where(
            Medicine.brand_name == normalised_brand).limit(1)
        return (await self.session.execute(stmt)).first() is not None

    async def drug_history(
        self, normalised_brand: str
    ) -> tuple[int, int, date | None, dict[str, int]]:
        """Alert history for one medicine across all manufacturers.

        Returns (alert_count, manufacturer_count, earliest_date, reason_counts).
        The reason distribution is what makes this actionable: a molecule failing
        the same test repeatedly across different makers is a pattern, and it is
        invisible in the published PDFs.
        """
        totals = await self.session.execute(
            select(
                func.count(CDSCOAlert.id),
                func.count(func.distinct(Batch.manufacturer_id)),
                func.min(CDSCOAlert.alert_date),
            )
            .select_from(CDSCOAlert)
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .join(Medicine, Batch.medicine_id == Medicine.id)
            .where(Medicine.brand_name == normalised_brand)
        )
        alert_count, manufacturer_count, earliest = totals.one()

        reasons = await self.session.execute(
            select(CDSCOAlert.nsq_reason, func.count(CDSCOAlert.id).label("n"))
            .select_from(CDSCOAlert)
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .join(Medicine, Batch.medicine_id == Medicine.id)
            .where(Medicine.brand_name == normalised_brand)
            .group_by(CDSCOAlert.nsq_reason)
            .order_by(func.count(CDSCOAlert.id).desc())
            .limit(10)
        )
        distribution = {reason: int(n)
                        for reason, n in reasons.all() if reason}
        return int(alert_count), int(manufacturer_count), earliest, distribution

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

    async def reason_exists(self, reason: str) -> bool:
        """Whether this exact text is a published NSQ reason in the registry.

        The constraint behind the explanation endpoint (§3.6). It is what makes
        the input a value we already hold rather than free text from a caller,
        so there is no path by which a user's own words reach an LLM prompt.

        Bound parameter, exact match, no pattern — a `LIKE` here would let a
        caller probe the registry one character at a time.
        """
        stmt = select(CDSCOAlert.id).where(
            CDSCOAlert.nsq_reason == reason).limit(1)
        return (await self.session.execute(stmt)).first() is not None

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

    async def recall_analytics(
        self,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        state_filter: str | None = None,
        zone_filter: str | None = None,
    ) -> RecallAnalyticsResponse:
        """Compute aggregated monthly, state, zone, and time-series metrics from published CDSCO alerts."""
        from app.core.geo import extract_state, get_zone_for_state
        from app.schemas.registry import (
            DateRangeOut,
            MonthlyRecallCount,
            RecallAnalyticsResponse,
            StateRecallCount,
            TimeSeriesRecallCount,
            ZoneRecallCount,
        )

        stmt = select(CDSCOAlert.alert_date, CDSCOAlert.manufacturer_reported).where(
            CDSCOAlert.alert_date.is_not(None)
        )

        if date_from:
            stmt = stmt.where(CDSCOAlert.alert_date >= date_from)
        if date_to:
            stmt = stmt.where(CDSCOAlert.alert_date <= date_to)

        stmt = stmt.order_by(CDSCOAlert.alert_date.asc())

        rows = (await self.session.execute(stmt)).all()

        total_alerts = 0
        min_date: date | None = None
        max_date: date | None = None

        monthly_counts: dict[str, int] = {}
        state_counts: dict[tuple[str, str], int] = {}
        zone_counts: dict[str, int] = {}
        ts_counts: dict[tuple[str, str, str], int] = {}

        target_state_clean = state_filter.strip().lower() if state_filter else None
        target_zone_clean = zone_filter.strip().lower() if zone_filter else None

        for row in rows:
            alert_date: date = row[0]
            mfg_reported: str = row[1] or ""

            state = extract_state(mfg_reported)
            zone = get_zone_for_state(state)

            if target_state_clean and state.lower() != target_state_clean:
                continue
            if target_zone_clean and zone.lower() != target_zone_clean:
                continue

            total_alerts += 1
            if min_date is None or alert_date < min_date:
                min_date = alert_date
            if max_date is None or alert_date > max_date:
                max_date = alert_date

            month_key = alert_date.strftime("%Y-%m")
            monthly_counts[month_key] = monthly_counts.get(month_key, 0) + 1

            state_key = (state, zone)
            state_counts[state_key] = state_counts.get(state_key, 0) + 1

            zone_counts[zone] = zone_counts.get(zone, 0) + 1

            ts_key = (month_key, state, zone)
            ts_counts[ts_key] = ts_counts.get(ts_key, 0) + 1

        # Format sorted results
        monthly = [
            MonthlyRecallCount(month=m, count=c)
            for m, c in sorted(monthly_counts.items(), key=lambda x: x[0])
        ]
        by_state = [
            StateRecallCount(state=s, zone=z, count=c)
            for (s, z), c in sorted(state_counts.items(), key=lambda x: (-x[1], x[0][0]))
        ]
        by_zone = [
            ZoneRecallCount(zone=z, count=c)
            for z, c in sorted(zone_counts.items(), key=lambda x: (-x[1], x[0]))
        ]
        time_series = [
            TimeSeriesRecallCount(month=m, state=s, zone=z, count=c)
            for (m, s, z), c in sorted(ts_counts.items(), key=lambda x: (x[0][0], -x[1], x[0][1]))
        ]

        # Use effective filter range if specified, otherwise data min/max
        effective_from = date_from or min_date
        effective_to = date_to or max_date

        return RecallAnalyticsResponse(
            total_alerts=total_alerts,
            date_range=DateRangeOut(from_=effective_from, to=effective_to),
            monthly=monthly,
            by_state=by_state,
            by_zone=by_zone,
            time_series=time_series,
        )
