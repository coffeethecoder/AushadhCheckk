"""Repository for backward-channel enrolment (`monitored_batches`)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.monitoring import MonitoredBatch


class MonitoringRepository:
    """Data access for a user's standing interest in batch numbers.

    Every method takes `user_id` and applies it inside the same query
    (CLAUDE.md §3.2).
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def enrol(
        self,
        *,
        user_id: uuid.UUID,
        scan_id: uuid.UUID,
        batch_number: str,
        drug_name: str | None = None,
        manufacturer: str | None = None,
    ) -> bool:
        """Register a batch for monitoring. Returns whether a new row was created.

        `ON CONFLICT DO NOTHING` against the (user_id, batch_number) constraint
        rather than a SELECT-then-INSERT: enrolment happens inline on every scan,
        so the check-then-write race is real, and losing it would surface to the
        user as a 500 on an ordinary second scan of the same strip.
        """
        stmt = (
            pg_insert(MonitoredBatch)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                scan_id=scan_id,
                batch_number=batch_number[:100],
                drug_name=drug_name[:255] if drug_name else None,
                manufacturer=manufacturer[:255] if manufacturer else None,
            )
            .on_conflict_do_nothing(constraint="uq_monitored_batches_user_batch")
        )
        result = await self.session.execute(stmt)
        return bool(result.rowcount)

    async def is_enrolled(self, user_id: uuid.UUID, batch_number: str) -> bool:
        """Whether this user is already watching this batch."""
        stmt = select(MonitoredBatch.id).where(
            MonitoredBatch.user_id == user_id,
            MonitoredBatch.batch_number == batch_number,
        )
        return (await self.session.execute(stmt.limit(1))).first() is not None

    async def count_for_user(self, user_id: uuid.UUID) -> int:
        """How many batches this user is watching, for the dashboard tile."""
        stmt = (
            select(func.count())
            .select_from(MonitoredBatch)
            .where(MonitoredBatch.user_id == user_id)
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def count_all(self) -> int:
        """Distinct batches under monitoring across all users.

        Zone 5 states "N batches currently monitored" (Round2 §Zone 5), so this
        counts batches rather than enrolments — two users watching the same strip
        is one batch being watched, and inflating it would be a small lie on a
        screen whose whole job is not overstating things.
        """
        stmt = select(func.count(func.distinct(MonitoredBatch.batch_number)))
        return int((await self.session.execute(stmt)).scalar_one())

    async def all_for_export(
        self, user_id: uuid.UUID, *, limit: int
    ) -> tuple[list[MonitoredBatch], bool]:
        """Every enrolment the user holds, for the DPDP export."""
        stmt = (
            select(MonitoredBatch)
            .where(MonitoredBatch.user_id == user_id)
            .order_by(MonitoredBatch.created_at.desc())
            .limit(limit + 1)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return rows[:limit], len(rows) > limit

    async def get_for_scan(self, user_id: uuid.UUID, scan_id: uuid.UUID) -> MonitoredBatch | None:
        """The enrolment created by one of the user's own scans."""
        stmt = select(MonitoredBatch).where(
            MonitoredBatch.scan_id == scan_id,
            MonitoredBatch.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
