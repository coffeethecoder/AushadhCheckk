"""Repository for past verification results (the scan audit log)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.verification_log import VerificationLog


class ScanRepository:
    """Data access layer for previously recorded verifications."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        scan_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> VerificationLog | None:
        """Fetch one past verification.

        SECURITY — INCOMPLETE OWNERSHIP FILTER (CLAUDE.md §3.2).

        `verification_logs` has no `user_id` column yet, because there is no user
        model or authentication in the codebase at all. The `user_id` parameter
        exists so the filter can be added in the *same* query the moment auth
        lands — `.where(VerificationLog.id == scan_id, VerificationLog.user_id ==
        user_id)` — rather than being bolted on as a fetch-then-compare.

        Until then this endpoint is readable by anyone holding the id. Scan ids
        are UUIDv4 and therefore unguessable, but that is obscurity, not access
        control, and scan history is health-adjacent personal data under the DPDP
        Act (§3.9). **This must not ship to production as-is.**
        """
        stmt = select(VerificationLog).where(VerificationLog.id == scan_id)
        if user_id is not None:
            # Ownership goes in the same query, never a post-fetch comparison.
            stmt = stmt.where(VerificationLog.user_id == user_id)  # type: ignore[attr-defined]
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
