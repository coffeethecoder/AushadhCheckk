"""Repository for the backward-channel inbox (`user_alerts`)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.monitoring import MonitoredBatch, UserAlert
from app.models.source import Source


class UserAlertRepository:
    """Data access for delivered backward-channel notifications.

    Reads and writes are owner-filtered in the same query (CLAUDE.md §3.2). The
    one exception is `fan_out`, which runs as part of ingestion and is not
    reachable from a request handler.
    """

    MAX_LIMIT = 100

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def inbox(self, user_id: uuid.UUID, *, limit: int = 50) -> list[UserAlert]:
        """The user's alerts, unread first then newest, excluding dismissed.

        `read_at IS NULL` sorts first because an unread recall notice is the
        single most time-sensitive thing this product ever shows anyone.
        """
        limit = min(max(1, limit), self.MAX_LIMIT)
        stmt = (
            select(UserAlert)
            .options(
                selectinload(UserAlert.alert).selectinload(CDSCOAlert.source),
                selectinload(UserAlert.monitored_batch),
            )
            .where(
                UserAlert.user_id == user_id,
                UserAlert.dismissed_at.is_(None),
            )
            .order_by(
                UserAlert.read_at.is_(None).desc(),
                UserAlert.notified_at.desc(),
                UserAlert.id.desc(),
            )
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def all_for_export(
        self, user_id: uuid.UUID, *, limit: int
    ) -> tuple[list[UserAlert], bool]:
        """Every alert delivered to the user, for the DPDP export.

        Dismissed alerts included, unlike `inbox`. Dismissing hides a row from
        the user's view; it does not mean we stopped holding it, and an export
        that omitted them would misstate what we store.
        """
        stmt = (
            select(UserAlert)
            .options(
                selectinload(UserAlert.alert),
                selectinload(UserAlert.monitored_batch),
            )
            .where(UserAlert.user_id == user_id)
            .order_by(UserAlert.notified_at.desc())
            .limit(limit + 1)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return rows[:limit], len(rows) > limit

    async def unread_count(self, user_id: uuid.UUID) -> int:
        """Header-bell count. Called on every authenticated page, so keep it cheap."""
        stmt = (
            select(func.count())
            .select_from(UserAlert)
            .where(
                UserAlert.user_id == user_id,
                UserAlert.read_at.is_(None),
                UserAlert.dismissed_at.is_(None),
            )
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def mark_read(self, user_id: uuid.UUID, alert_id: uuid.UUID) -> bool:
        """Mark one of the user's own alerts read. Returns whether a row changed.

        The owner predicate is part of the UPDATE, so another user's alert id
        matches nothing and the router answers 404 without confirming the row
        exists. Already-read alerts are left alone so the original read time
        survives.
        """
        result = await self.session.execute(
            update(UserAlert)
            .where(
                UserAlert.id == alert_id,
                UserAlert.user_id == user_id,
                UserAlert.read_at.is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )
        if result.rowcount:
            await self.session.commit()
            return True

        # Nothing changed: either the alert is not ours, or it was already read.
        # Distinguish the two so a repeat click is a 204 rather than a 404.
        await self.session.rollback()
        return await self._exists(user_id, alert_id)

    async def dismiss(self, user_id: uuid.UUID, alert_id: uuid.UUID) -> bool:
        """Hide one of the user's own alerts.

        The row stays. Deleting it would let the next ingest sweep deliver the
        same published alert again, which is the one behaviour guaranteed to make
        someone stop trusting the notifications.
        """
        now = datetime.now(UTC)
        result = await self.session.execute(
            update(UserAlert)
            .where(
                UserAlert.id == alert_id,
                UserAlert.user_id == user_id,
                UserAlert.dismissed_at.is_(None),
            )
            .values(dismissed_at=now, read_at=func.coalesce(UserAlert.read_at, now))
        )
        if result.rowcount:
            await self.session.commit()
            return True

        await self.session.rollback()
        return await self._exists(user_id, alert_id)

    async def _exists(self, user_id: uuid.UUID, alert_id: uuid.UUID) -> bool:
        """Whether this alert belongs to this user. Owner-filtered."""
        stmt = select(UserAlert.id).where(
            UserAlert.id == alert_id,
            UserAlert.user_id == user_id,
        )
        return (await self.session.execute(stmt.limit(1))).first() is not None

    async def count_delivered(self) -> int:
        """Total notifications delivered, for the admin dashboard."""
        stmt = select(func.count()).select_from(UserAlert)
        return int((await self.session.execute(stmt)).scalar_one())

    async def fan_out(self) -> int:
        """Match monitored batches against newly ingested alerts. Returns rows created.

        **This is the backward channel.** One INSERT ... SELECT rather than a
        Python loop: the sweep runs inside the ingest transaction, and a
        per-enrolment round trip over a registry of this size would make the
        ingest slow enough that someone would eventually move it to a queue and
        forget it.

        Two predicates carry the logic:

        - `sources.ingested_at > monitored_batches.created_at` — notify only
          about alerts that arrived *after* the user scanned. Without it, anyone
          scanning an already-recalled batch would be told twice: once on screen,
          once in the inbox. `cdsco_alerts` has no timestamp of its own, so the
          source document's ingest time is the honest proxy for "when we learned
          this".
        - `ON CONFLICT DO NOTHING` — makes a re-run deliver nothing new, so a
          repeated ingest of the same document is safe.
        """
        source_rows = (
            select(
                # The model's `default=uuid.uuid4` is a Python-side default and
                # never fires for INSERT ... SELECT, so the key is generated in
                # the database. gen_random_uuid() is built in from Postgres 13.
                func.gen_random_uuid().label("id"),
                MonitoredBatch.user_id.label("user_id"),
                MonitoredBatch.id.label("monitored_batch_id"),
                CDSCOAlert.id.label("alert_id"),
                MonitoredBatch.scan_id.label("scan_id"),
            )
            .select_from(MonitoredBatch)
            .join(Batch, Batch.batch_number == MonitoredBatch.batch_number)
            .join(CDSCOAlert, CDSCOAlert.batch_id == Batch.id)
            .join(Source, CDSCOAlert.source_id == Source.id)
            .where(Source.ingested_at > MonitoredBatch.created_at)
            .distinct()
        )

        stmt = (
            pg_insert(UserAlert)
            .from_select(
                ["id", "user_id", "monitored_batch_id", "alert_id", "scan_id"],
                source_rows,
            )
            .on_conflict_do_nothing(constraint="uq_user_alerts_user_alert")
        )
        result = await self.session.execute(stmt)
        return int(result.rowcount or 0)
