"""Repository for problem reports (P14)."""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.report import ProblemReport

# No I, O, 0 or 1 — the reference gets read aloud and written down.
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_reference(now: datetime | None = None) -> str:
    """A short, quotable reference like `AC-2608-4417`.

    The date segment makes it sortable by eye when someone quotes one, and the
    random tail is `secrets`-generated rather than sequential: a guessable
    reference would let anyone enumerate other people's reports.
    """
    moment = now or datetime.now(UTC)
    tail = "".join(secrets.choice(_ALPHABET) for _ in range(4))
    return f"AC-{moment:%y%m}-{tail}"


class ReportRepository:
    """Data access for the support and data-quality inbox."""

    MAX_LIMIT = 100

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, **fields: Any) -> ProblemReport:
        """Store one report, retrying on the (rare) reference collision.

        A 32-character alphabet over four places is ~1M combinations per month,
        so a collision is unlikely but not impossible, and returning a 500 for
        one would be a poor outcome on a form someone is using to tell us
        something is wrong.
        """
        for _ in range(5):
            report = ProblemReport(reference=generate_reference(), **fields)
            self.session.add(report)
            try:
                await self.session.flush()
            except IntegrityError:
                await self.session.rollback()
                continue
            return report
        raise RuntimeError("Could not allocate a report reference")

    async def search(
        self, *, status: str | None = None, kind: str | None = None, page: int = 1, limit: int = 20
    ) -> tuple[list[ProblemReport], int]:
        """Newest first, for admin triage."""
        page = max(1, page)
        limit = min(max(1, limit), self.MAX_LIMIT)

        base = select(ProblemReport)
        if status:
            base = base.where(ProblemReport.status == status)
        if kind:
            base = base.where(ProblemReport.kind == kind)

        total = int(
            (
                await self.session.execute(select(func.count()).select_from(base.subquery()))
            ).scalar_one()
        )
        rows = await self.session.execute(
            base.order_by(ProblemReport.created_at.desc(), ProblemReport.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows.scalars().all()), total

    async def count_open(self) -> int:
        """Open reports, for the admin dashboard."""
        stmt = select(func.count()).select_from(ProblemReport).where(ProblemReport.status == "open")
        return int((await self.session.execute(stmt)).scalar_one())

    async def get(self, report_id: uuid.UUID) -> ProblemReport | None:
        """One report. Admin-only at the router — reports are not owner-readable."""
        stmt = select(ProblemReport).where(ProblemReport.id == report_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()
