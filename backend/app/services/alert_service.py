"""The backward channel: batch monitoring and the alerts it delivers (L5).

CDSCO publishes an alert weeks or months after a person has already bought the
medicine, and today nothing reaches them — the recall pathway is a compliance
chain where every actor's duty ends the moment they pass the notice onward.
This service is the piece that closes it.

Two halves:

- **Enrolment** happens on every scan by a signed-in user, and explicitly
  through `POST /scan/{id}/monitor`. It records a standing interest in a batch
  number.
- **Fan-out** happens on ingest: newly published alerts are matched against
  every enrolment, and a notification is written for each affected user.

Invariant I1 is untouched here. Nothing in this service decides a verdict; it
matches an already-published alert to a batch number a user asked us to watch.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import is_searchable_batch, normalize_batch_number
from app.models.monitoring import UserAlert
from app.repositories.monitoring_repo import MonitoringRepository
from app.repositories.scan_repo import ScanRepository
from app.repositories.user_alert_repo import UserAlertRepository
from app.schemas.alerts import UserAlertOut
from app.schemas.verification import Monitoring


def _as_datetime(value: object) -> datetime:
    """Widen a date column to the ISO-8601 UTC datetime the API contract uses."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if hasattr(value, "year"):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)  # type: ignore[union-attr]
    return datetime.now(UTC)


class AlertService:
    """Backward-channel enrolment, delivery and inbox."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.monitoring = MonitoringRepository(session)
        self.alerts = UserAlertRepository(session)
        self.scans = ScanRepository(session)

    # ------------------------------------------------------------------
    # Enrolment
    # ------------------------------------------------------------------

    async def enrol_from_scan(
        self,
        *,
        user_id: uuid.UUID,
        scan_id: uuid.UUID,
        batch_number: str,
        drug_name: str | None = None,
        manufacturer: str | None = None,
    ) -> bool:
        """Register a scanned batch for monitoring.

        Called inline from the verification path for a signed-in user — Round2
        §Zone 5 specifies enrolment is automatic there, and the card states it.
        A guest is not enrolled: guest scans are session-scoped and deliberately
        not linked to a person (§3.9), and there would be nobody to notify.

        An unsearchable batch number is not enrolled either. Watching "---"
        would guarantee a notification that can never arrive.
        """
        normalised = normalize_batch_number(batch_number)
        if not normalised or not is_searchable_batch(normalised):
            return False

        return await self.monitoring.enrol(
            user_id=user_id,
            scan_id=scan_id,
            batch_number=normalised,
            drug_name=drug_name,
            manufacturer=manufacturer,
        )

    async def enrol_by_scan_id(self, user_id: uuid.UUID, scan_id: uuid.UUID) -> bool | None:
        """Enrol the batch behind one of the user's own scans (`POST /scan/{id}/monitor`).

        Returns None when the scan is not the caller's, so the router can answer
        404 without confirming the row exists. The scan is fetched owner-filtered
        in the same query (§3.2) — the id arriving from the client is never
        trusted to be one the user owns.
        """
        log = await self.scans.get_by_id(scan_id, user_id)
        if log is None:
            return None

        created = await self.enrol_from_scan(
            user_id=user_id,
            scan_id=scan_id,
            batch_number=log.batch_input,
            drug_name=log.drug_input,
            manufacturer=log.manufacturer_input,
        )
        await self.session.commit()
        return created

    async def monitoring_state(self, user_id: uuid.UUID | None, batch_number: str) -> Monitoring:
        """Zone 5's card state for one batch.

        `monitored_batch_count` is the **global** figure behind "N batches
        currently monitored" (Round2 §Zone 5), not the user's own count — it is
        there to show the channel is real and in use.
        """
        total = await self.monitoring.count_all()
        if user_id is None:
            return Monitoring(enrolled=False, monitored_batch_count=total)

        normalised = normalize_batch_number(batch_number)
        enrolled = bool(normalised) and await self.monitoring.is_enrolled(user_id, normalised)
        return Monitoring(enrolled=enrolled, monitored_batch_count=total)

    # ------------------------------------------------------------------
    # Inbox
    # ------------------------------------------------------------------

    async def inbox(self, user_id: uuid.UUID, *, limit: int = 50) -> list[UserAlertOut]:
        """The user's own alerts, unread first."""
        rows = await self.alerts.inbox(user_id, limit=limit)
        return [self._to_out(row) for row in rows]

    async def unread_count(self, user_id: uuid.UUID | None) -> int:
        """Unread alerts for the header bell. A guest has none — 0, not 401."""
        if user_id is None:
            return 0
        return await self.alerts.unread_count(user_id)

    async def mark_read(self, user_id: uuid.UUID, alert_id: uuid.UUID) -> bool:
        """Mark one of the user's own alerts read."""
        return await self.alerts.mark_read(user_id, alert_id)

    async def dismiss(self, user_id: uuid.UUID, alert_id: uuid.UUID) -> bool:
        """Dismiss one of the user's own alerts."""
        return await self.alerts.dismiss(user_id, alert_id)

    # ------------------------------------------------------------------
    # Fan-out
    # ------------------------------------------------------------------

    async def sweep(self) -> int:
        """Re-check every monitored batch against newly ingested alerts.

        Run at the end of each ingest. Returns the number of notifications
        created. Safe to run repeatedly: the unique constraint on
        (user_id, alert_id) means a second pass over the same data delivers
        nothing new.
        """
        return await self.alerts.fan_out()

    # ------------------------------------------------------------------

    @staticmethod
    def _to_out(row: UserAlert) -> UserAlertOut:
        """Map a delivered alert to the frontend's `UserAlert`."""
        alert = row.alert
        monitored = row.monitored_batch
        return UserAlertOut(
            id=row.id,
            scan_id=row.scan_id,
            # The published alert's id, which is what `/batch/{id}` accepts.
            batch_id=alert.id if alert else row.alert_id,
            drug_name=(alert.drug_name_reported if alert else None)
            or (monitored.drug_name if monitored else None)
            or "Unknown medicine",
            batch_number=monitored.batch_number if monitored else "",
            manufacturer=(alert.manufacturer_reported if alert else None)
            or (monitored.manufacturer if monitored else None)
            or "Unknown manufacturer",
            nsq_reason=alert.nsq_reason if alert else "",
            alert_published_at=_as_datetime(alert.alert_date if alert else None),
            notified_at=row.notified_at,
            read=row.read_at is not None,
        )
