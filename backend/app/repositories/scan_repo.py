"""Repository for past verification results (the scan audit log)."""

import uuid
from datetime import date

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.verification_log import VerificationLog


class ScanRepository:
    """Data access layer for previously recorded verifications.

    Every method here takes `user_id` and applies it inside the SAME query
    (CLAUDE.md §3.2). Never fetch-then-compare: a query that returns the row and
    checks ownership afterwards has already leaked whether the row exists, and
    it is one early `return` away from leaking the row itself.
    """

    MAX_LIMIT = 100

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        scan_id: uuid.UUID,
        user_id: uuid.UUID | None,
        guest_key_hash: str | None = None,
    ) -> VerificationLog | None:
        """Fetch one past verification belonging to `user_id`.

        A guest (`user_id=None`) may read only a guest scan bound to their own
        session — same owner filter, in the same query (§3.2, §3.9). A guest
        with no session cookie (`guest_key_hash=None`) reads nothing.
        """
        if user_id is None:
            if guest_key_hash is None:
                return None
            owner = (
                VerificationLog.user_id.is_(None),
                VerificationLog.guest_key_hash == guest_key_hash,
            )
        else:
            owner = (VerificationLog.user_id == user_id,)
        stmt = select(VerificationLog).where(VerificationLog.id == scan_id, *owner)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def bind_guest(self, scan_id: uuid.UUID, guest_key_hash: str) -> None:
        """Tie a just-created guest scan to the guest's session cookie."""
        stmt = (
            update(VerificationLog)
            .where(VerificationLog.id == scan_id, VerificationLog.user_id.is_(None))
            .values(guest_key_hash=guest_key_hash)
        )
        await self.session.execute(stmt)

    def _history_filter(
        self,
        user_id: uuid.UUID,
        q: str | None,
        verdict: str | None,
        date_from: date | None,
        date_to: date | None,
    ) -> Select[tuple[VerificationLog]]:
        """Owner-scoped base query for history and its count."""
        stmt = select(VerificationLog).where(VerificationLog.user_id == user_id)

        if q:
            term = f"%{q}%"
            stmt = stmt.where(
                or_(
                    VerificationLog.batch_input.ilike(term),
                    VerificationLog.drug_input.ilike(term),
                )
            )
        if verdict:
            stmt = stmt.where(VerificationLog.verdict == verdict)
        if date_from:
            stmt = stmt.where(VerificationLog.created_at >= date_from)
        if date_to:
            stmt = stmt.where(VerificationLog.created_at <= date_to)
        return stmt

    async def history(
        self,
        user_id: uuid.UUID,
        *,
        q: str | None = None,
        verdict: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[VerificationLog], int]:
        """One page of the user's own scans, newest first."""
        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)

        base = self._history_filter(user_id, q, verdict, date_from, date_to)

        total = int(
            (
                await self.session.execute(select(func.count()).select_from(base.subquery()))
            ).scalar_one()
        )

        rows = await self.session.execute(
            base.order_by(VerificationLog.created_at.desc(), VerificationLog.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows.scalars().all()), total

    async def all_for_export(
        self, user_id: uuid.UUID, *, limit: int
    ) -> tuple[list[VerificationLog], bool]:
        """Every scan the user has, for the DPDP export. Returns (rows, truncated).

        Bounded, unlike the rest of the export's intent, and the tension is
        deliberate: the obligation is to hand over everything, but an unbounded
        SELECT is a denial of service against ourselves. So we take `limit + 1`
        rows and report honestly whether more exist, rather than silently
        capping and presenting a partial file as a complete one.
        """
        stmt = (
            select(VerificationLog)
            .where(VerificationLog.user_id == user_id)
            .order_by(VerificationLog.created_at.desc(), VerificationLog.id.desc())
            .limit(limit + 1)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return rows[:limit], len(rows) > limit

    async def count_all(self) -> int:
        """Every verification ever run, for the landing-page counter.

        Not owner-scoped, and deliberately so: this is an aggregate over the
        whole service with no row or identity exposed. It is the one query in
        this repository that does not take a `user_id`.
        """
        stmt = select(func.count()).select_from(VerificationLog)
        return int((await self.session.execute(stmt)).scalar_one())

    async def verdict_counts(self, user_id: uuid.UUID) -> dict[str, int]:
        """Per-verdict totals for the dashboard tiles, owner-scoped."""
        rows = await self.session.execute(
            select(VerificationLog.verdict, func.count(VerificationLog.id))
            .where(VerificationLog.user_id == user_id)
            .group_by(VerificationLog.verdict)
        )
        return {verdict: int(n) for verdict, n in rows.all()}

    async def delete_by_id(self, scan_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Delete one of the user's own scans. Returns whether a row went.

        The owner predicate is part of the DELETE itself, so someone else's scan
        id simply matches nothing — there is no window where the row is loaded
        and then rejected.
        """
        result = await self.session.execute(
            delete(VerificationLog).where(
                VerificationLog.id == scan_id,
                VerificationLog.user_id == user_id,
            )
        )
        await self.session.commit()
        return bool(result.rowcount)
