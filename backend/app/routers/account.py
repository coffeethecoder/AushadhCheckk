"""Account data rights: DPDP export and deletion (CLAUDE.md §3.9).

Both routes act on the caller's own account, resolved from the session. Neither
takes an account id, which is the simplest possible defence against the IDOR
this codebase is most exposed to: there is no id to tamper with.
"""

import logging

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.deps import ACCESS_COOKIE, REFRESH_COOKIE, CurrentUser, DbSession
from app.core.rate_limit import export_limiter
from app.schemas.account import AccountExport, DeleteAccountRequest
from app.services.account_service import AccountService
from app.services.auth_service import AuthError

logger = logging.getLogger("aushadhcheck.account")

router = APIRouter(prefix="/account", tags=["account"])


@router.get("/export", response_model=AccountExport, summary="Download your data")
async def export_data(user: CurrentUser, db: DbSession) -> AccountExport:
    """Everything we hold about the signed-in account (DPDP right to access).

    Rate limited per account: it is the most expensive read a user can trigger,
    and repeating it serves no purpose.

    Excludes password and token digests by construction — see `ExportedProfile`.
    """
    if export_limiter.is_limited(str(user.id)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You have requested your data several times recently. Try again later.",
            headers={"Retry-After": str(export_limiter.retry_after_seconds(str(user.id)))},
        )
    export_limiter.record(str(user.id))

    # Identifier and outcome only. The export body is the single most sensitive
    # payload this service produces and must never reach a log (§3.9).
    logger.info("account_export user=%s", user.id)
    return await AccountService(db).export(user)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, summary="Delete your account")
async def delete_account(
    payload: DeleteAccountRequest,
    user: CurrentUser,
    db: DbSession,
    request: Request,
    response: Response,
) -> None:
    """Erase the account and everything linked to it (DPDP right to erasure).

    Irreversible, and it ends monitoring on every batch the user has scanned —
    so they stop being warned about batches they may still be holding. The UI
    says so before this is called; that warning is part of the feature, not
    decoration.
    """
    try:
        await AccountService(db).delete(user, payload.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    # The account is gone; the cookies must go with it, or the browser keeps
    # presenting a session for a user that no longer exists.
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path="/")
    request.cookies.clear()

    logger.info("account_deleted user=%s", user.id)
