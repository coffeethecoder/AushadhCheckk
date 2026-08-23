"""Authentication API router (CLAUDE.md §3.1, §3.2)."""

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.config import settings
from app.core.deps import ACCESS_COOKIE, REFRESH_COOKIE, CurrentUser, DbSession
from app.core.rate_limit import (
    login_account_limiter,
    login_ip_limiter,
    reset_request_limiter,
)
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfilePatch,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.services.auth_service import AuthError, AuthService, SessionTokens, to_user_out

logger = logging.getLogger("aushadhcheck.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookies(response: Response, tokens: SessionTokens) -> None:
    """Write the session as httpOnly cookies.

    httpOnly so XSS cannot read them, SameSite=Strict so they do not ride along
    on cross-site requests, Secure everywhere but local development (§3.1).
    Tokens never touch localStorage — there, any XSS becomes account takeover.
    """
    common: dict[str, Any] = {
        "httponly": True,
        "secure": settings.cookies_secure,
        "samesite": settings.COOKIE_SAMESITE,
        "path": "/",
    }
    response.set_cookie(
        ACCESS_COOKIE,
        tokens.access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        **common,
    )
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        **common,
    )


def _clear_session_cookies(response: Response) -> None:
    """Remove both cookies. Server-side revocation happens separately."""
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path="/", samesite=settings.COOKIE_SAMESITE)


def _client_ip(request: Request) -> str:
    """Best-effort client address for per-IP throttling.

    X-Forwarded-For is attacker-controlled unless a trusted proxy sets it. Our
    nginx does (infra/nginx/nginx.conf), and it also applies its own limit, so
    this is defence in depth rather than the only control.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.get("/me", response_model=UserOut, summary="Current session")
async def me(user: CurrentUser) -> UserOut:
    """The signed-in user.

    A 401 here is the normal guest case, not an error — the frontend renders the
    public landing page from it (api-contract.md).
    """
    return to_user_out(user)


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
)
async def register(payload: RegisterRequest, response: Response, db: DbSession) -> UserOut:
    """Register and sign in.

    `role` accepts only `patient` or `pharmacist`; the schema rejects `admin`
    outright rather than downgrading it, so a client cannot believe it succeeded
    (§3.2). Admin comes from the server-side ADMIN_EMAILS allowlist.
    """
    try:
        user, tokens = await AuthService(db).register(payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    _set_session_cookies(response, tokens)
    return user


@router.post("/login", response_model=UserOut, summary="Sign in")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> UserOut:
    """Sign in.

    Failure is always the same message and the same status, whether or not the
    account exists (§3.1). Throttled per account and per IP: the first stops one
    account being ground down, the second stops one host spraying many.
    """
    account_key = payload.email.strip().lower()
    ip_key = _client_ip(request)

    for limiter, key in ((login_account_limiter, account_key), (login_ip_limiter, ip_key)):
        if limiter.is_limited(key):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait a few minutes and try again.",
                headers={"Retry-After": str(limiter.retry_after_seconds(key))},
            )

    try:
        user, tokens = await AuthService(db).login(payload.email, payload.password)
    except AuthError as exc:
        # Count the failure against both budgets.
        login_account_limiter.record(account_key)
        login_ip_limiter.record(ip_key)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # A legitimate user who mistyped twice should not carry those attempts.
    login_account_limiter.reset(account_key)
    _set_session_cookies(response, tokens)
    return user


@router.post("/refresh", response_model=UserOut, summary="Rotate the session")
async def refresh(request: Request, response: Response, db: DbSession) -> UserOut:
    """Exchange a refresh token for a new pair.

    The presented token is revoked; replaying a spent one kills the whole
    family, on the assumption it was stolen (§3.1).
    """
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    try:
        user, tokens = await AuthService(db).refresh(raw)
    except AuthError as exc:
        _clear_session_cookies(response)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    _set_session_cookies(response, tokens)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out")
async def logout(request: Request, response: Response, db: DbSession) -> None:
    """Sign out, revoking the refresh token server-side.

    Deleting the cookie alone is not logout — the token would stay valid.
    """
    await AuthService(db).logout(request.cookies.get(REFRESH_COOKIE))
    _clear_session_cookies(response)


@router.post(
    "/forgot-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Request a password reset link",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: DbSession,
) -> None:
    """Send a reset link, if that address has an account.

    **Always 204**, whatever the address. Responding differently for a known
    email — a different status, a different message, or a visibly different
    delay — makes this form an account-enumeration oracle (§3.1).

    Throttled per address: without a limit this endpoint is a free way to send
    mail to anyone on our behalf. The limiter is checked but a hit still returns
    204, so it cannot be used to probe which addresses exist either.
    """
    key = payload.email.strip().lower()
    if not reset_request_limiter.is_limited(key):
        reset_request_limiter.record(key)
        await AuthService(db).request_password_reset(payload.email)
    else:
        logger.info("password_reset.throttled", extra={"ip": _client_ip(request)})


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Complete a password reset",
)
async def reset_password(payload: ResetPasswordRequest, response: Response, db: DbSession) -> None:
    """Set a new password using a reset token.

    Ends every existing session and invalidates every other outstanding reset
    link for the account (§3.1).
    """
    try:
        await AuthService(db).reset_password(payload.token, payload.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # If the browser happened to hold a session, it is dead now.
    _clear_session_cookies(response)


@router.patch("/me", response_model=UserOut, summary="Update profile")
async def update_me(
    payload: ProfilePatch,
    user: CurrentUser,
    db: DbSession,
) -> UserOut:
    """Update profile, language and notification preferences.

    Role and email are not accepted here (§3.2).
    """
    try:
        return await AuthService(db).update_profile(user, payload)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change password",
)
async def change_password(
    payload: ChangePasswordRequest,
    user: CurrentUser,
    response: Response,
    db: DbSession,
) -> None:
    """Change the password, ending every session including this one."""
    try:
        await AuthService(db).change_password(user, payload.current_password, payload.new_password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    _clear_session_cookies(response)
