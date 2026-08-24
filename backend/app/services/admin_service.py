"""Admin dashboard aggregates (P16)."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.verification_log import VerificationLog
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.review_repo import ReviewRepository
from app.repositories.source_repo import SourceRepository
from app.repositories.user_alert_repo import UserAlertRepository
from app.schemas.admin import AdminStats, VerdictSplit
from app.schemas.verification import VerificationVerdict


class AdminService:
    """Read-only operational counters. Admin-guarded at the router."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.batches = BatchRepository(session)
        self.alerts = AlertRepository(session)
        self.sources = SourceRepository(session)
        self.user_alerts = UserAlertRepository(session)
        self.review = ReviewRepository(session)

    async def stats(self) -> AdminStats:
        """Everything the dashboard can honestly report.

        Unmeasured figures stay `None`; see `AdminStats` for why that matters
        more on this page than elsewhere.
        """
        verdict_rows = await self.session.execute(
            select(VerificationLog.verdict, func.count(VerificationLog.id)).group_by(
                VerificationLog.verdict
            )
        )
        counts = {verdict: int(n) for verdict, n in verdict_rows.all()}

        accounts = int(
            (await self.session.execute(select(func.count()).select_from(User))).scalar_one()
        )

        return AdminStats(
            registry_size=await self.batches.count_all(),
            alerts_published=await self.alerts.count_all(),
            registry_updated_at=await self.sources.latest_ingested_at(),
            total_scans=sum(counts.values()),
            scans_by_verdict=VerdictSplit(
                recalled=counts.get(VerificationVerdict.RECALLED.value, 0),
                no_alert_on_record=counts.get(VerificationVerdict.NO_ALERT_ON_RECORD.value, 0),
                not_in_registry=counts.get(VerificationVerdict.NOT_IN_REGISTRY.value, 0),
            ),
            accounts=accounts,
            parse_accuracy=None,
            # Now measurable: the backward channel writes a row per delivery.
            # The other two stay None until there is something real to count —
            # a plausible number on this page is how it ends up in a slide.
            alerts_delivered=await self.user_alerts.count_delivered(),
            # Also measurable now. `parse_accuracy` stays None: it needs a
            # labelled held-out set, and there is not one.
            review_queue_depth=await self.review.count_pending(),
        )
