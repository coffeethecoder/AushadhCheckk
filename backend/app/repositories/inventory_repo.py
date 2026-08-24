"""Repository for pharmacist stock (P12-P15).

**Every method takes `user_id` and applies it inside the SAME query**
(CLAUDE.md §3.2). This is the largest by-id surface in the codebase — a stock
list, a bulk check and a per-item action all address rows by id — and it is
exactly where IDOR lands if ownership is ever checked after the fetch instead of
inside it.
"""

import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.inventory import InventoryItem, InventoryStatus


class InventoryRepository:
    """Data access for one pharmacy's stock."""

    MAX_LIMIT = 100
    # A bulk operation is bounded: an unbounded list of ids is a denial of
    # service against ourselves, injection or not.
    MAX_BULK = 500

    _SORTS: ClassVar[dict[str, tuple[Any, ...]]] = {
        "recent": (InventoryItem.updated_at.desc(), InventoryItem.id.desc()),
        "drug": (InventoryItem.drug_name.asc(), InventoryItem.id.asc()),
        "expiry": (InventoryItem.expiry_date.asc().nulls_last(), InventoryItem.id.asc()),
    }

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def get(self, item_id: uuid.UUID, user_id: uuid.UUID) -> InventoryItem | None:
        """One of the caller's own items. Another pharmacy's id matches nothing."""
        stmt = select(InventoryItem).where(
            InventoryItem.id == item_id,
            InventoryItem.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_many(self, item_ids: list[uuid.UUID], user_id: uuid.UUID) -> list[InventoryItem]:
        """The caller's own items from a list of ids.

        Ids the caller does not own are simply absent from the result — the
        ownership predicate is part of the IN query, so a mixed list cannot leak
        one row while returning another.
        """
        if not item_ids:
            return []
        stmt = select(InventoryItem).where(
            InventoryItem.id.in_(item_ids[: self.MAX_BULK]),
            InventoryItem.user_id == user_id,
        )
        return list((await self.session.execute(stmt)).scalars().all())

    def _filtered(self, user_id: uuid.UUID, status: str | None, q: str | None) -> Select[Any]:
        """Owner-scoped base query for the listing and its count."""
        stmt = select(InventoryItem).where(InventoryItem.user_id == user_id)
        if status:
            stmt = stmt.where(InventoryItem.status == status)
        if q:
            term = f"%{q}%"
            stmt = stmt.where(
                or_(
                    InventoryItem.drug_name.ilike(term),
                    InventoryItem.batch_number.ilike(term),
                    InventoryItem.manufacturer.ilike(term),
                )
            )
        return stmt

    async def search(
        self,
        user_id: uuid.UUID,
        *,
        status: str | None = None,
        q: str | None = None,
        sort: str = "recent",
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[InventoryItem], int]:
        """One page of the pharmacy's own stock."""
        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)
        order_by = self._SORTS.get(sort, self._SORTS["recent"])

        base = self._filtered(user_id, status, q)
        total = int(
            (
                await self.session.execute(select(func.count()).select_from(base.subquery()))
            ).scalar_one()
        )
        rows = await self.session.execute(
            base.order_by(*order_by).offset((page - 1) * limit).limit(limit)
        )
        return list(rows.scalars().all()), total

    async def status_counts(self, user_id: uuid.UUID) -> dict[str, int]:
        """Per-status totals for the dashboard tiles, owner-scoped."""
        rows = await self.session.execute(
            select(InventoryItem.status, func.count(InventoryItem.id))
            .where(InventoryItem.user_id == user_id)
            .group_by(InventoryItem.status)
        )
        return {status: int(n) for status, n in rows.all()}

    async def last_checked_at(self, user_id: uuid.UUID) -> datetime | None:
        """When this pharmacy last ran a check over any item."""
        stmt = select(func.max(InventoryItem.last_checked_at)).where(
            InventoryItem.user_id == user_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def stocked_manufacturers(self, user_id: uuid.UUID, limit: int = 200) -> list[str]:
        """Distinct manufacturers this pharmacy actually stocks.

        Drives `/pharmacy/relevant-alerts`. Without this filter that endpoint is
        just the public feed; with it, it is the reason a pharmacist opens the
        app at all.
        """
        stmt = (
            select(InventoryItem.manufacturer)
            .where(InventoryItem.user_id == user_id)
            .distinct()
            .limit(limit)
        )
        return [m for m in (await self.session.execute(stmt)).scalars().all() if m]

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    async def upsert(
        self,
        *,
        user_id: uuid.UUID,
        drug_name: str,
        batch_number: str,
        manufacturer: str,
        quantity: int,
        expiry_date: Any = None,
    ) -> InventoryItem:
        """Add an item, or update the quantity if the pharmacy already has it.

        `ON CONFLICT DO UPDATE` rather than a SELECT-then-INSERT: re-importing a
        CSV is routine, and the check-then-write race would surface to the user
        as a 500 on an ordinary second import.
        """
        stmt = (
            pg_insert(InventoryItem)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                drug_name=drug_name,
                batch_number=batch_number,
                manufacturer=manufacturer,
                quantity=quantity,
                expiry_date=expiry_date,
                status=InventoryStatus.UNVERIFIED.value,
            )
            .on_conflict_do_update(
                constraint="uq_inventory_owner_batch_drug",
                set_={
                    "quantity": quantity,
                    "manufacturer": manufacturer,
                    "expiry_date": expiry_date,
                    "updated_at": datetime.now(UTC),
                },
            )
            .returning(InventoryItem)
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def flag_newly_alerted(self) -> int:
        """Re-check every stocked batch against newly published alerts.

        The pharmacist half of the backward channel. A patient's scan is
        re-checked through `monitored_batches`; a pharmacy's shelf is re-checked
        here, so a chemist learns that stock they are holding was flagged
        without having to think to ask.

        One UPDATE ... FROM rather than a per-item loop: this runs inside the
        ingest and a pharmacy can hold thousands of rows.

        **It only ever flags, never clears.** A published alert is not withdrawn
        in our data model, so an item losing its flag could only mean a matching
        failure — and silently clearing a flag on stock someone is holding is the
        worst outcome this system can produce.
        """
        now = datetime.now(UTC)
        newly = (
            select(
                InventoryItem.id.label("item_id"),
                CDSCOAlert.id.label("alert_id"),
                CDSCOAlert.nsq_reason.label("nsq_reason"),
            )
            .select_from(InventoryItem)
            .join(Batch, Batch.batch_number == InventoryItem.batch_number)
            .join(CDSCOAlert, CDSCOAlert.batch_id == Batch.id)
            .where(InventoryItem.status != InventoryStatus.FLAGGED.value)
            .distinct(InventoryItem.id)
            .subquery()
        )
        result = await self.session.execute(
            update(InventoryItem)
            .where(InventoryItem.id == newly.c.item_id)
            .values(
                status=InventoryStatus.FLAGGED.value,
                matched_alert_id=newly.c.alert_id,
                nsq_reason=newly.c.nsq_reason,
                last_checked_at=now,
                updated_at=now,
            )
        )
        return int(result.rowcount or 0)

    async def delete(self, item_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Remove one of the caller's own items. Returns whether a row went.

        The owner predicate is part of the DELETE, so another pharmacy's id
        matches nothing — there is no window where the row is loaded and then
        rejected.
        """
        result = await self.session.execute(
            delete(InventoryItem).where(
                InventoryItem.id == item_id,
                InventoryItem.user_id == user_id,
            )
        )
        return bool(result.rowcount)
