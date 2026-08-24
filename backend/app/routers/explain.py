"""Plain-language explanation of an NSQ reason (P17, CLAUDE.md §3.6, I6).

**This is not a chat endpoint.** It accepts one NSQ reason that already exists
in our registry and nothing else. A caller cannot send arbitrary text, so there
is no path by which a user's words reach a model prompt.

The verification path calls the same service inline for a recalled batch, under
a tight time budget, so this endpoint exists for callers that have a finding in
hand and want the gloss on its own.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import OptionalUser
from app.core.exceptions import RateLimitedError
from app.core.rate_limit import explain_limiter
from app.db import get_db
from app.schemas.explain import ExplainRequest, ExplainResponse
from app.services.explain_service import ExplainService

logger = logging.getLogger("aushadhcheck.explain")

router = APIRouter(prefix="/explain", tags=["explain"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("", response_model=ExplainResponse, summary="Explain an NSQ finding")
async def explain(
    payload: ExplainRequest,
    request: Request,
    user: OptionalUser,
    db: DbSession,
) -> ExplainResponse:
    """Turn a laboratory finding into two sentences a patient can read.

    Open to guests, because the scan flow is. Rate limited per user or per IP:
    every miss costs a model call, and an unthrottled endpoint that spends money
    per request is a billing denial-of-service (§3.6).

    A finding we do not recognise returns `null` rather than an error — the
    caller shows the original text, which is the honest fallback.
    """
    bucket = f"user:{user.id}" if user else f"ip:{_client_ip(request)}"
    if await explain_limiter.is_limited(bucket):
        raise RateLimitedError(
            "Too many explanation requests. Please wait a moment.",
            retry_after=await explain_limiter.retry_after_seconds(bucket),
        )
    await explain_limiter.record(bucket)

    explanation = await ExplainService(db).explain(payload.reason, language=payload.language)
    return ExplainResponse(explanation=explanation, language=payload.language)
