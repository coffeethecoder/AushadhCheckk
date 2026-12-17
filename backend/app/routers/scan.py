"""Scan and batch verification API router."""

import hashlib
import secrets
import uuid
from datetime import date
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ml_client import MLServiceUnavailableError, ml_client
from app.config import settings
from app.core.client_ip import client_ip
from app.core.deps import CurrentUser, OptionalUser
from app.core.exceptions import (
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
    UpstreamUnavailableError,
)
from app.core.rate_limit import upload_limiter
from app.core.upload import UploadRejectedError, sanitise_image
from app.db import get_db
from app.schemas.alerts import MonitorEnrolment
from app.schemas.verification import (
    ExtractedFieldsOut,
    ManualScanRequest,
    PackagingEvidence,
    ScanHistoryResults,
    ScanSummary,
    TextRegion,
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
    VerifyScanRequest,
)
from app.services.alert_service import AlertService
from app.services.verification_service import VerificationService

router = APIRouter(prefix="/scan", tags=["scan"])

DbSession = Annotated[AsyncSession, Depends(get_db)]

# Guest scans are session-scoped (§3.9): the guest holds a random token in this
# HttpOnly cookie, the scan stores only its SHA-256, and reading a guest scan
# back needs the cookie. Before, any guest holding a scan id could read it.
GUEST_COOKIE = "ac_guest"
GUEST_COOKIE_MAX_AGE = 7 * 24 * 60 * 60


def _guest_key_hash(token: str | None) -> str | None:
    return hashlib.sha256(token.encode()).hexdigest() if token else None


async def _bind_to_guest(
    result: VerificationResponse, http: Request, response: Response, service: VerificationService
) -> None:
    """Tie a guest's scan to their cookie, issuing one on their first scan."""
    token = http.cookies.get(GUEST_COOKIE) or secrets.token_urlsafe(32)
    response.set_cookie(
        GUEST_COOKIE,
        token,
        max_age=GUEST_COOKIE_MAX_AGE,
        httponly=True,
        secure=settings.cookies_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    await service.bind_guest_scan(uuid.UUID(str(result.id)), _guest_key_hash(token))


@router.post(
    "/manual",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify batch number manually",
    description="Deterministic verification of a manually entered batch number against the CDSCO registry.",
)
async def verify_manual(
    payload: ManualScanRequest,
    db: DbSession,
    user: OptionalUser,
    http: Request,
    response: Response,
) -> VerificationResponse:
    """Perform deterministic verification on a manual batch number."""
    service = VerificationService(db)
    request = VerificationRequest(batch_number=payload.batch_number)
    result = await service.verify(request, user_id=user.id if user else None)
    if user is None:
        await _bind_to_guest(result, http, response, service)
    return result


@router.post(
    "/verify",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify user-confirmed packaging scan",
    description="Deterministic verification of confirmed packaging fields against the CDSCO registry (Invariant I1).",
)
async def verify_scan(
    payload: VerifyScanRequest,
    db: DbSession,
    user: OptionalUser,
    http: Request,
    response: Response,
) -> VerificationResponse:
    """Perform deterministic verification on user-confirmed packaging fields."""
    service = VerificationService(db)
    request = VerificationRequest(
        batch_number=payload.batch_number,
        drug_name=payload.drug_name,
        manufacturer=payload.manufacturer,
        # Carried through for the Zone 4 packaging checks. They run after the
        # verdict and cannot influence it (Invariant I1).
        mfg_date=payload.mfg_date,
        exp_date=payload.exp_date,
        raw_text=payload.raw_text,
        packaging_evidence=payload.packaging_evidence,
    )
    result = await service.verify(request, user_id=user.id if user else None)
    if user is None:
        await _bind_to_guest(result, http, response, service)
    return result


@router.post(
    "/image",
    response_model=ExtractedFieldsOut,
    status_code=status.HTTP_200_OK,
    summary="Read a strip photo (does NOT verify)",
)
async def scan_image(
    request: Request,
    user: OptionalUser,
    images: Annotated[
        list[UploadFile] | None, File(description="1-2 photos: front and back")
    ] = None,
    file: Annotated[UploadFile | None, File(description="Single photo")] = None,
) -> ExtractedFieldsOut:
    """Extract fields from a photo for the user to confirm.

    **Invariant I4: this does not verify.** It returns what OCR read so the user
    can correct it; `/scan/verify` then takes the confirmed values. We never
    check machine-read text against the registry.

    **Invariant I1** follows from that: nothing here reaches a verdict field.

    Every file is validated by magic bytes, re-encoded and stripped of EXIF
    before it leaves this process (§3.4) — the bytes forwarded to the ML service
    are ours, not the caller's.
    """
    uploads = images or ([file] if file else [])
    if not uploads:
        raise InvalidInputError("Attach at least one photo.")
    if len(uploads) > 2:
        raise InvalidInputError("At most two photos: front and back.")

    # Per-user when signed in, per-IP otherwise. The ML pipeline is expensive,
    # which makes this a trivial denial-of-service vector without a limit (§3.4).
    bucket = f"user:{user.id}" if user else f"ip:{client_ip(request)}"
    if await upload_limiter.is_limited(bucket):
        raise RateLimitedError(
            "Too many photos uploaded. Please wait a few minutes.",
            retry_after=await upload_limiter.retry_after_seconds(bucket),
        )
    await upload_limiter.record(bucket)

    sanitised: list[tuple[str, bytes, str]] = []
    for upload in uploads:
        raw = await upload.read()
        try:
            clean = sanitise_image(raw)
        except UploadRejectedError as exc:
            raise InvalidInputError(exc.message) from exc
        sanitised.append((clean.filename, clean.content, clean.content_type))

    try:
        fields = await ml_client.extract_fields(sanitised)
    except MLServiceUnavailableError as exc:
        # 503, not 500: the request was fine, the reader is not available. The
        # UI can offer manual entry instead of showing a generic failure.
        raise UpstreamUnavailableError(str(exc)) from exc

    return ExtractedFieldsOut(
        # Not a saved scan — nothing is verified or recorded yet (I4). This id
        # only correlates the confirmation step with this upload.
        scan_id=uuid.uuid4().hex,
        batch_number=fields.batch_number,
        drug_name=fields.drug_name,
        manufacturer=fields.manufacturer,
        mfg_date=fields.mfg_date,
        exp_date=fields.exp_date,
        confidence=fields.confidence,
        regions={k: TextRegion(**v) for k, v in fields.regions.items()},
        image_url=None,
        raw_text=fields.raw_text,
        packaging_evidence=(
            PackagingEvidence.model_validate(fields.packaging_evidence)
            if fields.packaging_evidence
            else None
        ),
    )


@router.get(
    "/summary",
    response_model=ScanSummary,
    summary="Owner-scoped dashboard counts",
)
async def summary(user: CurrentUser, db: DbSession) -> ScanSummary:
    """Counts for the patient dashboard, scoped to the signed-in user.

    Deliberately has no "safe" total: adding `no_alert_on_record` into something
    reassuring would break Invariant I2 by arithmetic.
    """
    return await VerificationService(db).summary(user.id)


@router.get(
    "/history",
    response_model=ScanHistoryResults,
    summary="The user's own scan history",
)
async def history(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    verdict: VerificationVerdict | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ScanHistoryResults:
    """Paginated scan history, newest first.

    Owner-filtered inside the query (§3.2) — there is no code path that reads
    another user's scans and then discards them.
    """
    return await VerificationService(db).history(
        user.id,
        q=q,
        verdict=verdict.value if verdict else None,
        date_from=date_from,
        date_to=date_to,
        page=page,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# KEEP THE `/{scan_id}` ROUTES LAST. FastAPI matches in declaration order, so a
# literal segment declared below `/{scan_id}` is unreachable: it lands on the
# parameterised handler and fails as "summary" is not a UUID — a 422 rather than
# the 404 you would expect, which reads as a validation bug rather than a
# missing endpoint. Add new literal paths ABOVE this line.
# ---------------------------------------------------------------------------
@router.delete(
    "/{scan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of your own scans",
)
async def delete_scan(scan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Delete a scan from the user's history (P8).

    Someone else's scan is a 404, not a 403: a 403 confirms the resource exists
    (§3.2). The owner predicate is part of the DELETE statement itself.
    """
    if not await VerificationService(db).delete_scan(scan_id, user.id):
        raise NotFoundError("Scan not found")


@router.get(
    "/{scan_id}",
    response_model=VerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch a past verification result",
    description="Returns the verdict originally served for this scan. Never recomputed.",
)
async def get_scan(
    scan_id: uuid.UUID,
    db: DbSession,
    user: OptionalUser,
    http: Request,
) -> VerificationResponse:
    """Retrieve one previously recorded verification.

    A scan that does not exist, or one belonging to another user, is a 404
    rather than a 403 — a 403 would confirm the resource exists (§3.2). The
    owner predicate is part of the same query.
    """
    service = VerificationService(db)
    result = await service.get_scan(
        scan_id,
        user_id=user.id if user else None,
        guest_key_hash=None if user else _guest_key_hash(http.cookies.get(GUEST_COOKIE)),
    )
    if result is None:
        raise NotFoundError("Scan not found")
    return result


@router.post(
    "/{scan_id}/monitor",
    response_model=MonitorEnrolment,
    status_code=status.HTTP_200_OK,
    summary="Watch this batch for future alerts",
)
async def monitor_scan(scan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> MonitorEnrolment:
    """Enrol the batch behind this scan in the backward channel (Zone 5).

    Signing in already enrols every scan automatically, so this endpoint exists
    for the explicit CTA and for a guest who scanned first and created an account
    afterwards. It is idempotent — enrolling twice is a success, not a conflict.

    Requires an account: there is nobody to notify otherwise. The scan is fetched
    owner-filtered in the same query, so another user's scan id is a 404 and does
    not confirm the row exists (§3.2).
    """
    enrolled = await AlertService(db).enrol_by_scan_id(user.id, scan_id)
    if enrolled is None:
        raise NotFoundError("Scan not found")
    return MonitorEnrolment(enrolled=True)
