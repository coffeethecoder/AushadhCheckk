"""Public registry lookup and search service (P1, P10, P11)."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdsco_alert import CDSCOAlert
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.registry import RegistryFacets, RegistryStats, SearchResults
from app.schemas.verification import BatchRecordOut, RecordSource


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

    async def stats(self) -> RegistryStats:
        """Landing-page counters.

        `scans_performed` and `batches_monitored` are 0 until the scan-history
        and backward-channel tables exist. Returning a real 0 is correct; a
        fabricated number on the landing page would undercut the whole claim.
        """
        return RegistryStats(
            batch_records=await self.batch_repo.count_all(),
            alerts=await self.alert_repo.count_all(),
            scans_performed=0,
            batches_monitored=0,
            registry_updated_at=await self.source_repo.latest_ingested_at(),
        )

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
        """Distinct filter values for the P11 dropdowns."""
        values = await self.alert_repo.facets()
        return RegistryFacets(
            manufacturers=values["manufacturers"],
            reasons=values["reasons"],
            labs=values["labs"],
        )
