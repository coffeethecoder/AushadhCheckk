"""Pharmacist stock checking (P12-P15).

The pharmacist half of the product. A patient checks one strip; a pharmacy holds
hundreds of batches and has no way to ask "is anything on my shelf recalled?" —
the published PDFs cannot answer that, and this is what does.

**Invariant I1 holds here exactly as it does in the scan path**: the status of a
stocked batch is a deterministic registry lookup. Nothing on this path consults
a model, and the same normalisation runs, so an item and a scan of the same
strip cannot disagree.

Inventory checks deliberately do NOT write scan history or enrol batches in the
backward channel. A pharmacist re-checking 400 items is not 400 patient scans,
and letting it look like that would inflate the counters the landing page quotes
and the dashboard reports.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.normalization import (
    is_searchable_batch,
    normalize_batch_number,
    normalize_manufacturer_name,
)
from app.models.inventory import VERDICT_TO_STATUS, InventoryItem, InventoryStatus
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.inventory_repo import InventoryRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.inventory import (
    BulkCheckResult,
    BulkImportResult,
    BulkRow,
    InventoryItemOut,
    InventoryPatch,
    InventoryResults,
    NewInventoryItem,
    PharmacySummary,
)
from app.schemas.verification import BatchRecordOut, VerificationVerdict
from app.services.registry_service import to_batch_record


class InventoryService:
    """Stock list, registry checks and bulk import for one pharmacy."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.items = InventoryRepository(session)
        self.batches = BatchRepository(session)
        self.alerts = AlertRepository(session)
        self.sources = SourceRepository(session)

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    async def list_items(
        self,
        user_id: uuid.UUID,
        *,
        status: str | None = None,
        q: str | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> InventoryResults:
        """One page of the pharmacy's own stock."""
        rows, total = await self.items.search(user_id, status=status, q=q, page=page, limit=limit)
        return InventoryResults(
            results=[self._to_out(row) for row in rows],
            total=total,
            page=page,
            limit=limit,
        )

    async def summary(self, user_id: uuid.UUID) -> PharmacySummary:
        """Dashboard counts. No combined "clear" total, by design."""
        counts = await self.items.status_counts(user_id)
        return PharmacySummary(
            total_items=sum(counts.values()),
            flagged=counts.get(InventoryStatus.FLAGGED.value, 0),
            unverified=counts.get(InventoryStatus.UNVERIFIED.value, 0),
            last_full_check_at=await self.items.last_checked_at(user_id),
            registry_updated_at=await self.sources.latest_ingested_at(),
        )

    async def relevant_alerts(self, user_id: uuid.UUID, limit: int = 5) -> list[BatchRecordOut]:
        """Published alerts against manufacturers this pharmacy stocks.

        Filtered to their own suppliers, which is the difference between a feed
        worth opening and the public one. A pharmacy with no stock recorded gets
        an empty list rather than the general feed — implying relevance we have
        not established would be the wrong default here.
        """
        stocked = await self.items.stocked_manufacturers(user_id)
        if not stocked:
            return []

        # Filtered in SQL, not by scanning a window of the recent feed. Scanning
        # would mean a pharmacy whose supplier was flagged outside that window
        # is told there is nothing for their suppliers — absence reported as
        # reassurance, which is the failure Invariant I2 exists to prevent.
        normalised = sorted({normalize_manufacturer_name(name) for name in stocked})
        alerts = await self.alerts.recent_for_manufacturers(normalised, limit=limit)
        return [to_batch_record(alert) for alert in alerts]

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------

    async def create(self, user_id: uuid.UUID, payload: NewInventoryItem) -> InventoryItemOut:
        """Add one item and check it immediately.

        Checking on add rather than leaving it `unverified` is deliberate: an
        item added and never checked is the one most likely to be the problem,
        and asking the pharmacist to remember a second step invites exactly that.
        """
        item = await self.items.upsert(
            user_id=user_id,
            drug_name=payload.drug_name.strip(),
            batch_number=normalize_batch_number(payload.batch_number),
            manufacturer=payload.manufacturer.strip(),
            quantity=payload.quantity,
            expiry_date=payload.expiry_date,
        )
        await self._check_item(item)
        await self.session.commit()
        return self._to_out(item)

    async def update(
        self, item_id: uuid.UUID, user_id: uuid.UUID, patch: InventoryPatch
    ) -> InventoryItemOut:
        """Edit one of the caller's own items, or record an action on it."""
        item = await self.items.get(item_id, user_id)
        if item is None:
            raise NotFoundError("Inventory item not found")

        rechecked = False
        if patch.drug_name is not None:
            item.drug_name = patch.drug_name.strip()
        if patch.manufacturer is not None:
            item.manufacturer = patch.manufacturer.strip()
        if patch.quantity is not None:
            item.quantity = patch.quantity
        if patch.expiry_date is not None:
            item.expiry_date = patch.expiry_date
        if patch.batch_number is not None:
            item.batch_number = normalize_batch_number(patch.batch_number)
            # The batch number IS the lookup key, so changing it invalidates the
            # old status. Leaving a stale `flagged` on a corrected batch number
            # would be a false alarm; leaving a stale clear one would be worse.
            await self._check_item(item)
            rechecked = True
        if patch.action is not None:
            item.action = patch.action.value

        if not rechecked:
            item.updated_at = datetime.now(UTC)
        await self.session.commit()
        return self._to_out(item)

    async def delete(self, item_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Remove one of the caller's own items. Owner-filtered in the DELETE."""
        removed = await self.items.delete(item_id, user_id)
        await self.session.commit()
        return removed

    async def check(self, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[InventoryItemOut]:
        """Re-check selected items against the registry.

        Ids the caller does not own are simply absent from the result — the
        ownership predicate is inside the query, so a mixed list cannot be used
        to probe another pharmacy's stock.
        """
        items = await self.items.get_many(ids, user_id)
        for item in items:
            await self._check_item(item)
        await self.session.commit()
        return [self._to_out(item) for item in items]

    async def bulk_check(self, rows: list[BulkRow]) -> list[BulkCheckResult]:
        """Check parsed CSV rows **without writing anything** (P14).

        The pharmacist reviews the results and then decides whether to import.
        Writing on check would mean an accidental upload silently becomes their
        stock list.
        """
        results: list[BulkCheckResult] = []
        for row in rows:
            if row.error:
                # The client could not parse it; we will not pretend we checked.
                results.append(
                    BulkCheckResult(
                        row_number=row.row_number,
                        batch_number=row.batch_number,
                        drug_name=row.drug_name,
                        manufacturer=row.manufacturer,
                        quantity=row.quantity,
                        verdict=VerificationVerdict.NOT_IN_REGISTRY,
                    )
                )
                continue

            verdict, alert = await self._lookup(row.batch_number)
            results.append(
                BulkCheckResult(
                    row_number=row.row_number,
                    batch_number=normalize_batch_number(row.batch_number),
                    drug_name=row.drug_name,
                    manufacturer=row.manufacturer,
                    quantity=row.quantity,
                    verdict=verdict,
                    batch_id=alert.id if alert else None,
                    nsq_reason=alert.nsq_reason if alert else None,
                )
            )
        return results

    async def bulk_import(
        self, user_id: uuid.UUID, rows: list[BulkCheckResult]
    ) -> BulkImportResult:
        """Write already-checked rows into stock (P14, final step)."""
        imported = 0
        for row in rows:
            if not row.batch_number.strip():
                continue
            item = await self.items.upsert(
                user_id=user_id,
                drug_name=(row.drug_name or "Unnamed medicine").strip(),
                batch_number=normalize_batch_number(row.batch_number),
                manufacturer=(row.manufacturer or "Unknown manufacturer").strip(),
                quantity=row.quantity or 0,
            )
            # Re-checked server-side rather than trusting the verdict the client
            # sends back. A client-supplied status is a client-supplied claim,
            # and this one decides whether a box gets pulled off a shelf.
            await self._check_item(item)
            imported += 1
        await self.session.commit()
        return BulkImportResult(imported=imported)

    # ------------------------------------------------------------------

    async def _lookup(self, batch_number: str) -> tuple[VerificationVerdict, object | None]:
        """The deterministic registry lookup behind every status (Invariant I1).

        Same normalisation and same exact match as the scan path, so a stocked
        item and a scanned strip of the same batch can never disagree.
        """
        normalised = normalize_batch_number(batch_number)
        if not normalised or not is_searchable_batch(normalised):
            return VerificationVerdict.NOT_IN_REGISTRY, None

        matches = await self.batches.find_by_batch_number(normalised)
        if not matches:
            return VerificationVerdict.NO_ALERT_ON_RECORD, None

        for batch in matches:
            alerts = await self.alerts.find_alerts_for_batch(batch.id)
            if alerts:
                return VerificationVerdict.RECALLED, alerts[0]
        return VerificationVerdict.NO_ALERT_ON_RECORD, None

    async def _check_item(self, item: InventoryItem) -> None:
        """Apply a fresh registry lookup to one stocked item."""
        verdict, alert = await self._lookup(item.batch_number)
        item.status = VERDICT_TO_STATUS[verdict.value].value
        item.matched_alert_id = getattr(alert, "id", None)
        item.nsq_reason = getattr(alert, "nsq_reason", None)
        item.last_checked_at = datetime.now(UTC)
        item.updated_at = datetime.now(UTC)

    @staticmethod
    def _to_out(item: InventoryItem) -> InventoryItemOut:
        return InventoryItemOut(
            id=item.id,
            drug_name=item.drug_name,
            batch_number=item.batch_number,
            manufacturer=item.manufacturer,
            quantity=item.quantity,
            expiry_date=item.expiry_date,
            status=InventoryStatus(item.status),
            last_checked_at=item.last_checked_at,
            batch_id=item.matched_alert_id,
            nsq_reason=item.nsq_reason,
            action=item.action,  # type: ignore[arg-type]
        )
