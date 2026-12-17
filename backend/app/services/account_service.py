"""DPDP data export and account deletion (CLAUDE.md §3.9).

Both are obligations under India's Digital Personal Data Protection Act 2023.
The thing being protected is scan history: what medicines a person takes, when
they checked, and which batches they still hold. That is health-adjacent
personal data, and it is the most sensitive thing this system stores.

Two rules shape everything below:

1. **The export is complete or it says it isn't.** A partial file presented as
   the whole record is worse than no export, because the person believes they
   now know what we hold.
2. **The deletion is real.** No soft-delete flag, no "anonymised" rows retained
   for analytics. A verification row carries a batch number and a timestamp,
   which is re-identifiable against the person's own records.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import off_loop, verify_password
from app.models.user import User
from app.repositories.monitoring_repo import MonitoringRepository
from app.repositories.scan_repo import ScanRepository
from app.repositories.user_alert_repo import UserAlertRepository
from app.repositories.user_repo import RefreshTokenRepository, UserRepository
from app.schemas.account import (
    AccountExport,
    ExportedAlert,
    ExportedMonitoredBatch,
    ExportedProfile,
    ExportedScan,
)
from app.schemas.verification import VerificationVerdict
from app.services.auth_service import AuthError

# Per-collection ceiling. High enough that no real account reaches it, low
# enough that one request cannot materialise an unbounded result set. When it is
# hit, `truncated` says so.
EXPORT_LIMIT = 5_000

NOTICE = (
    "This file contains everything AushadhCheck holds about your account. "
    "Passwords and session tokens are deliberately excluded: we store only "
    "irreversible cryptographic digests of those, and including them here "
    "would create a risk to you rather than give you information about "
    "yourself. Batch checks are records of what you looked up — they are not "
    "medical records, and they are not advice."
)


def _as_datetime(value: object) -> datetime:
    """Widen a date column to an ISO-8601 UTC datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if hasattr(value, "year"):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)  # type: ignore[union-attr]
    return datetime.now(UTC)


class AccountService:
    """Export and erasure for one account. Every query is owner-scoped."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.tokens = RefreshTokenRepository(session)
        self.scans = ScanRepository(session)
        self.monitoring = MonitoringRepository(session)
        self.alerts = UserAlertRepository(session)

    async def export(self, user: User) -> AccountExport:
        """Everything held about `user`, as a downloadable document.

        Sourced from the user object the session already resolved, so there is
        no by-id lookup here to get wrong — the only account this can ever
        export is the caller's own.
        """
        scans, scans_truncated = await self.scans.all_for_export(user.id, limit=EXPORT_LIMIT)
        monitored, monitored_truncated = await self.monitoring.all_for_export(
            user.id, limit=EXPORT_LIMIT
        )
        alerts, alerts_truncated = await self.alerts.all_for_export(user.id, limit=EXPORT_LIMIT)

        return AccountExport(
            exported_at=datetime.now(UTC),
            account=ExportedProfile(
                id=user.id,
                name=user.name,
                email=user.email,
                role=user.role.value,
                language=user.language,
                notify_email=user.notify_email,
                notify_sms=user.notify_sms,
                pharmacy_name=user.pharmacy_name,
                drug_license_number=user.drug_license_number,
                pharmacy_address=user.pharmacy_address,
                created_at=user.created_at,
            ),
            scans=[
                ExportedScan(
                    id=row.id,
                    batch_number=row.batch_input,
                    drug_name=row.drug_input,
                    manufacturer=row.manufacturer_input,
                    verdict=VerificationVerdict(row.verdict),
                    verified_at=row.created_at,
                )
                for row in scans
            ],
            monitored_batches=[
                ExportedMonitoredBatch(
                    batch_number=row.batch_number,
                    drug_name=row.drug_name,
                    manufacturer=row.manufacturer,
                    enrolled_at=row.created_at,
                )
                for row in monitored
            ],
            alerts=[
                ExportedAlert(
                    id=row.id,
                    batch_number=row.monitored_batch.batch_number if row.monitored_batch else "",
                    drug_name=(row.alert.drug_name_reported if row.alert else None) or "",
                    manufacturer=(row.alert.manufacturer_reported if row.alert else None) or "",
                    nsq_reason=(row.alert.nsq_reason if row.alert else None) or "",
                    alert_published_at=_as_datetime(row.alert.alert_date if row.alert else None),
                    notified_at=row.notified_at,
                    read=row.read_at is not None,
                    dismissed=row.dismissed_at is not None,
                )
                for row in alerts
            ],
            truncated=scans_truncated or monitored_truncated or alerts_truncated,
            notice=NOTICE,
        )

    async def delete(self, user: User, password: str) -> None:
        """Erase the account after re-confirming the password.

        The session cookie alone is not sufficient authority for something
        irreversible — an unattended logged-in browser should not be one click
        from destroying someone's history. This is not an enumeration surface:
        the account is already known, so a precise "incorrect password" is fine
        here in a way it never is on login.

        Sessions are revoked before the delete so that if the transaction fails,
        the worst outcome is a signed-out user rather than a live session on a
        half-erased account.
        """
        if not await off_loop(verify_password, password, user.password_hash):
            raise AuthError("That password is not correct.", status_code=401)

        user_id: uuid.UUID = user.id
        await self.tokens.revoke_all_for_user(user_id)
        await self.users.delete(user_id)
        await self.session.commit()
