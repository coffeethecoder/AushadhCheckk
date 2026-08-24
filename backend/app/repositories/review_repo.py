"""Repository for the review queue and the audit trail (Invariant I3, §3.11)."""

import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.review import AuditLog, ReviewQueueItem, ReviewStatus


class ReviewRepository:
    """Data access for queued rows awaiting a human decision.

    Not owner-scoped: the queue belongs to the service, not to a user, and every
    route reaching it is behind `require_admin`. Authorisation is the guard, not
    a filter here.
    """

    MAX_LIMIT = 100

    # Sort keys mapped to hard-coded column objects. An identifier cannot be
    # bound as a parameter, so a client-supplied sort is looked up here or
    # rejected — never passed through as a string (§3.3).
    _SORTS: ClassVar[dict[str, tuple[Any, ...]]] = {
        "oldest": (ReviewQueueItem.created_at.asc(), ReviewQueueItem.id.asc()),
        "newest": (ReviewQueueItem.created_at.desc(), ReviewQueueItem.id.desc()),
        "confidence": (
            ReviewQueueItem.confidence.asc().nulls_last(),
            ReviewQueueItem.id.asc(),
        ),
    }

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, item_id: uuid.UUID) -> ReviewQueueItem | None:
        """One queued row with its source, for the review pane."""
        stmt = (
            select(ReviewQueueItem)
            .options(selectinload(ReviewQueueItem.source))
            .where(ReviewQueueItem.id == item_id)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    def _filtered(self, status: str | None, q: str | None, ingest_run: str | None) -> Select[Any]:
        """Shared WHERE clause for the listing and its count.

        Every value is a bound parameter — `ilike()` and `==` produce
        placeholders, never interpolated text.
        """
        stmt = select(ReviewQueueItem)
        if status and status != "all":
            stmt = stmt.where(ReviewQueueItem.status == status)
        if ingest_run:
            stmt = stmt.where(ReviewQueueItem.ingest_run == ingest_run)
        if q:
            term = f"%{q}%"
            stmt = stmt.where(
                or_(
                    ReviewQueueItem.draft_drug_name.ilike(term),
                    ReviewQueueItem.draft_batch_no.ilike(term),
                    ReviewQueueItem.draft_manufacturer.ilike(term),
                    ReviewQueueItem.source_document.ilike(term),
                )
            )
        return stmt

    async def search(
        self,
        *,
        status: str | None = ReviewStatus.PENDING.value,
        q: str | None = None,
        ingest_run: str | None = None,
        sort: str = "oldest",
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[ReviewQueueItem], int]:
        """One page of the queue. Returns (rows, total).

        Defaults to oldest-first: a queue worked newest-first leaves the oldest
        rows — the ones that have been keeping an alert out of the registry
        longest — permanently at the bottom.
        """
        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)
        order_by = self._SORTS.get(sort, self._SORTS["oldest"])

        base = self._filtered(status, q, ingest_run)
        total = int(
            (
                await self.session.execute(select(func.count()).select_from(base.subquery()))
            ).scalar_one()
        )
        rows = await self.session.execute(
            base.options(selectinload(ReviewQueueItem.source))
            .order_by(*order_by)
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows.scalars().all()), total

    async def count_pending(self) -> int:
        """Queue depth for the admin dashboard."""
        stmt = (
            select(func.count())
            .select_from(ReviewQueueItem)
            .where(ReviewQueueItem.status == ReviewStatus.PENDING.value)
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def ingest_runs(self, limit: int = 50) -> list[str]:
        """Distinct ingest runs present in the queue, for the filter dropdown."""
        stmt = (
            select(ReviewQueueItem.ingest_run)
            .distinct()
            .order_by(ReviewQueueItem.ingest_run.desc())
            .limit(limit)
        )
        return [r for r in (await self.session.execute(stmt)).scalars().all() if r]

    async def enqueue(self, **fields: Any) -> ReviewQueueItem:
        """Add one row to the queue. The only way rows get here."""
        item = ReviewQueueItem(**fields)
        self.session.add(item)
        await self.session.flush()
        return item

    async def resolve(
        self,
        item: ReviewQueueItem,
        *,
        status: ReviewStatus,
        actor_id: uuid.UUID,
        resolved_via: str,
        reject_reason: str | None = None,
        committed_alert_id: uuid.UUID | None = None,
    ) -> ReviewQueueItem:
        """Mark a queued row decided. Does not commit the transaction."""
        item.status = status.value
        item.resolved_by_id = actor_id
        item.resolved_via = resolved_via
        item.resolved_at = datetime.now(UTC)
        item.reject_reason = reject_reason
        item.committed_alert_id = committed_alert_id
        await self.session.flush()
        return item


class AuditRepository:
    """Append-only access to the audit trail (§3.11).

    There is deliberately no update or delete method. If one is ever needed the
    requirement has changed, and that should be a visible decision rather than a
    convenient helper someone reaches for.
    """

    MAX_LIMIT = 100

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def record(
        self,
        *,
        actor_id: uuid.UUID | None,
        actor_role: str | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        note: str | None = None,
    ) -> AuditLog:
        """Write one audit record. Does not commit — it belongs to the caller's
        transaction, so an action and its audit row land together or not at all."""
        entry = AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
            note=note,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def recent(
        self, *, action: str | None = None, page: int = 1, limit: int = 50
    ) -> tuple[list[AuditLog], int]:
        """Newest entries first, for the admin trail view."""
        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)

        base = select(AuditLog)
        if action:
            base = base.where(AuditLog.action == action)

        total = int(
            (
                await self.session.execute(select(func.count()).select_from(base.subquery()))
            ).scalar_one()
        )
        rows = await self.session.execute(
            base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows.scalars().all()), total
