"""Problem reports (P14).

The inbox for "this medicine looks wrong", "your record is wrong" and "the app
is broken". The middle one is the most valuable: a registry record disagreeing
with its source document is a defect in the thing the whole product rests on.

Nothing here transmits anything to a regulator, and nothing here interprets what
was submitted.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.report_repo import ReportRepository
from app.schemas.report import ReportOut, ReportReceipt, ReportRequest, ReportResults


class ReportService:
    """Submission and triage."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.reports = ReportRepository(session)

    async def submit(
        self, payload: ReportRequest, *, user_id: uuid.UUID | None = None
    ) -> ReportReceipt:
        """Store one report and return its quotable reference."""
        report = await self.reports.create(
            kind=payload.kind.value,
            description=payload.description.strip(),
            batch_number=payload.batch_number,
            scan_id=payload.scan_id,
            batch_id=payload.batch_id,
            contact_email=str(payload.contact_email) if payload.contact_email else None,
            user_id=user_id,
        )
        await self.session.commit()
        return ReportReceipt(id=report.id, reference=report.reference)

    async def search(
        self,
        *,
        status: str | None = None,
        kind: str | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> ReportResults:
        """One page of the triage inbox."""
        rows, total = await self.reports.search(status=status, kind=kind, page=page, limit=limit)
        return ReportResults(
            results=[ReportOut.model_validate(row, from_attributes=True) for row in rows],
            total=total,
            page=page,
            limit=limit,
        )
