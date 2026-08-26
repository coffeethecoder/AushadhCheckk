"""Public registry lookup and search service (P1, P10, P11)."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache, version_key
from app.models.cdsco_alert import CDSCOAlert
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.monitoring_repo import MonitoringRepository
from app.repositories.scan_repo import ScanRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.registry import (
    RecallAnalyticsResponse,
    RegistryFacets,
    RegistryStats,
    SearchResults,
)
from app.schemas.verification import BatchRecordOut, Coverage, RecordSource


def _as_datetime(value: date | None) -> datetime | None:
    """Widen a date column to the ISO-8601 UTC datetime the API contract uses."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


def to_batch_record(alert: CDSCOAlert) -> BatchRecordOut:
    """Map a stored alert to the frontend's `BatchRecord`.

    Invariant I7: provenance travels with every record. `pdf_url` and
    `page_number` stay null when the source feed genuinely lacks them — see the
    open item in docs/api-contract.md. A fabricated citation would be worse than
    an absent one.
    """
    source = alert.source
    return BatchRecordOut(
        id=alert.id,
        drug_name=alert.drug_name_reported,
        batch_number=alert.batch.batch_number if alert.batch else "",
        manufacturer=alert.manufacturer_reported,
        nsq_reason=alert.nsq_reason,
        testing_lab=alert.testing_lab,
        alert_published_at=_as_datetime(alert.alert_date) or datetime.now(UTC),
        source=RecordSource(
            pdf_url=source.pdf_url if source else None,
            page_number=alert.source_page,
            checksum=source.file_hash if source else None,
            ingested_at=source.ingested_at if source else None,
        ),
    )


class RegistryService:
    """Read-only access to the published alert registry. Public, no auth."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.alert_repo = AlertRepository(session)
        self.batch_repo = BatchRepository(session)
        self.source_repo = SourceRepository(session)
        self.scan_repo = ScanRepository(session)
        self.monitoring_repo = MonitoringRepository(session)

    async def stats(self) -> RegistryStats:
        """Landing-page counters.

        Every figure here is now a real count. `scans_performed` and
        `batches_monitored` used to be hardcoded 0 pending the scan-history and
        backward-channel tables; both exist, so the placeholders are gone. A
        stale zero on the landing page is worse than an absent number — it reads
        as "nobody uses this".
        """
        return RegistryStats(
            batch_records=await self.batch_repo.count_all(),
            alerts=await self.alert_repo.count_all(),
            scans_performed=await self.scan_repo.count_all(),
            batches_monitored=await self.monitoring_repo.count_all(),
            registry_updated_at=await self.source_repo.latest_ingested_at(),
        )

    async def coverage(self) -> Coverage:
        """What a search actually covers — the standalone form of Zone 1's line.

        Returned inline by `/scan/verify` as well; this endpoint exists so P11
        and the "what did you check against" link can state the same numbers
        without running a verification to get them.
        """
        last_ingest = await self.source_repo.latest_ingested_at()
        key = version_key("coverage", last_ingest)

        cached = await cache.get_json(key)
        if cached is not None:
            coverage = Coverage.model_validate(cached)
            # The monitored count is the one figure here that moves between
            # ingests — every scan by a signed-in user changes it — so it is
            # refreshed rather than served stale. The rest is registry state and
            # cannot have moved without changing the key.
            coverage.monitored_batch_count = await self.monitoring_repo.count_all()
            return coverage

        coverage = Coverage(
            total_batch_records=await self.batch_repo.count_all(),
            total_alerts_ingested=await self.alert_repo.count_all(),
            last_ingest_date=last_ingest,
            earliest_alert_date=_as_datetime(await self.alert_repo.earliest_alert_date()),
            monitored_batch_count=await self.monitoring_repo.count_all(),
        )
        await cache.set_json(key, coverage.model_dump(mode="json"))
        return coverage

    async def recent(self, limit: int = 5) -> list[BatchRecordOut]:
        """Most recently published alerts, newest first."""
        return [to_batch_record(a) for a in await self.alert_repo.recent(limit)]

    async def get(self, record_id: uuid.UUID) -> BatchRecordOut | None:
        """One registry record with full provenance (P10). Public and shareable."""
        alert = await self.alert_repo.get_with_context(record_id)
        return to_batch_record(alert) if alert else None

    async def search(
        self,
        *,
        q: str | None,
        manufacturer: str | None,
        reason: str | None,
        lab: str | None,
        date_from: date | None,
        date_to: date | None,
        sort: str,
        page: int,
        limit: int,
    ) -> SearchResults:
        """Full-text search over published alerts (P11)."""
        rows, total = await self.alert_repo.search(
            q=q,
            manufacturer=manufacturer,
            reason=reason,
            lab=lab,
            date_from=date_from,
            date_to=date_to,
            sort=sort,
            page=page,
            limit=limit,
        )
        return SearchResults(
            results=[to_batch_record(a) for a in rows],
            total=total,
            page=page,
            limit=limit,
        )

    async def facets(self) -> RegistryFacets:
        """Distinct filter values for the P11 dropdowns.

        Three DISTINCT scans over the alert table, run on every page load of the
        search screen, for values that cannot change between ingests. This is the
        clearest cache win in the codebase.
        """
        key = version_key("facets", await self.source_repo.latest_ingested_at())

        cached = await cache.get_json(key)
        if cached is not None:
            return RegistryFacets.model_validate(cached)

        values = await self.alert_repo.facets()
        facets = RegistryFacets(
            manufacturers=values["manufacturers"],
            reasons=values["reasons"],
            labs=values["labs"],
        )
        await cache.set_json(key, facets.model_dump(mode="json"))
        return facets

    async def recall_analytics(
        self,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        state: str | None = None,
        zone: str | None = None,
    ) -> RecallAnalyticsResponse:
        """Aggregated recall counts across months, states, zones, and combined time series."""
        last_ingest = await self.source_repo.latest_ingested_at()
        key = version_key(
            "recall_analytics",
            last_ingest,
            date_from.isoformat() if date_from else None,
            date_to.isoformat() if date_to else None,
            state.strip().lower() if state else None,
            zone.strip().lower() if zone else None,
        )

        cached = await cache.get_json(key)
        if cached is not None:
            return RecallAnalyticsResponse.model_validate(cached)

        response = await self.alert_repo.recall_analytics(
            date_from=date_from,
            date_to=date_to,
            state_filter=state,
            zone_filter=zone,
        )
        await cache.set_json(key, response.model_dump(mode="json"))
        return response
