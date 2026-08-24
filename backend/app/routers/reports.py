"""Problem reports — the support and data-quality inbox (P14).

`POST /reports` is **the only unauthenticated write in the system**, so it
carries its own controls: a per-IP rate limit, a hard length cap on the free
text, and no interpretation of what is submitted.

It does not file anything with a regulator. The UI links out to PvPI for that.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import OptionalUser, require_admin
from app.core.exceptions import RateLimitedError
from app.core.rate_limit import report_limiter
from app.db import get_db
from app.models.report import ReportKind, ReportStatus
from app.models.user import User
from app.schemas.report import ReportReceipt, ReportRequest, ReportResults
from app.services.report_service import ReportService

logger = logging.getLogger("aushadhcheck.reports")

router = APIRouter(prefix="/reports", tags=["reports"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]


def _client_ip(request: Request) -> str:
    """Best-effort client address for per-IP throttling."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post(
    "",
    response_model=ReportReceipt,
    status_code=status.HTTP_201_CREATED,
    summary="Report a problem",
)
async def submit_report(
    payload: ReportRequest,
    request: Request,
    user: OptionalUser,
    db: DbSession,
) -> ReportReceipt:
    """File a report. Works without an account.

    Rate limited per IP because this is an unauthenticated write: without a
    limit it is free storage and a way to flood the inbox.

    The description is untrusted free text. It is stored as data, shown to a
    human, and never interpreted, executed, or placed in a prompt (§3.6).
    """
    ip = _client_ip(request)
    if await report_limiter.is_limited(ip):
        raise RateLimitedError(
            "Several reports have been submitted from here recently. Please try again later.",
            retry_after=await report_limiter.retry_after_seconds(ip),
        )
    await report_limiter.record(ip)

    receipt = await ReportService(db).submit(payload, user_id=user.id if user else None)
    # Identifier and kind only. The description can contain anything a person
    # typed, including personal detail, and must not reach a log (§3.9).
    logger.info("report_submitted reference=%s kind=%s", receipt.reference, payload.kind.value)
    return receipt


@router.get("", response_model=ReportResults, summary="Triage inbox")
async def list_reports(
    _admin: AdminUser,
    db: DbSession,
    report_status: Annotated[ReportStatus | None, Query(alias="status")] = None,
    kind: ReportKind | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ReportResults:
    """Submitted reports, newest first. Admin only.

    Reports are not owner-readable: a report may name a batch, a pharmacy or a
    person, and the reporter is not entitled to read anyone else's.
    """
    return await ReportService(db).search(
        status=report_status.value if report_status else None,
        kind=kind.value if kind else None,
        page=page,
        limit=limit,
    )
