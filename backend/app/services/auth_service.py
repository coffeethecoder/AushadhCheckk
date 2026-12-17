"""Authentication and session management (CLAUDE.md §3.1, §3.2)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import AppError
from app.core.mailer import mailer
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    generate_reset_token,
    hash_password,
    hash_refresh_token,
    hash_reset_token,
    needs_rehash,
    off_loop,
    password_problem,
    refresh_expiry,
    reset_expiry,
    verify_password,
    verify_password_constant_time,
)
from app.models.user import User, UserRole
from app.repositories.review_repo import AuditRepository
from app.repositories.user_repo import (
    PasswordResetRepository,
    RefreshTokenRepository,
    UserRepository,
)
from app.schemas.auth import (
    NotificationPreferences,
    PharmacyDetails,
    ProfilePatch,
    RegisterRequest,
    UserOut,
)

# One message for every credential failure. Saying "no such account" would turn
# the login form into an account-enumeration oracle (§3.1).
INVALID_CREDENTIALS = "Invalid email or password"


class AuthError(AppError):
    """An authentication or account failure that is safe to show the caller.

    An `AppError`, so the global handler renders it and the routers no longer
    catch-and-re-raise it as an `HTTPException` (§4). `message` is kept as an
    alias for `detail` because call sites and tests read it.
    """

    status_code = 401
    code = "auth_failed"

    def __init__(self, message: str, status_code: int = 401, *, code: str | None = None) -> None:
        super().__init__(message, code=code, status_code=status_code)
        self.message = message


@dataclass
class SessionTokens:
    """A freshly issued token pair, for the router to set as cookies."""

    access_token: str
    refresh_token: str


def to_user_out(user: User) -> UserOut:
    """Map the ORM row to the session payload the frontend consumes."""
    pharmacy = None
    if user.role is UserRole.PHARMACIST and user.pharmacy_name:
        pharmacy = PharmacyDetails(
            name=user.pharmacy_name,
            license_number=user.drug_license_number or "",
            address=user.pharmacy_address,
        )
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        language=user.language,
        notifications=NotificationPreferences(email=user.notify_email, sms=user.notify_sms),
        pharmacy=pharmacy,
    )


class AuthService:
    """Registration, login, refresh rotation and profile updates."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.tokens = RefreshTokenRepository(session)
        self.resets = PasswordResetRepository(session)

    @staticmethod
    def resolve_role(requested: str) -> UserRole:
        """Decide the account role. **Server-side only.**

        The request may ask for `patient` or `pharmacist` (the schema rejects
        anything else). Sign-up never grants admin. It used to, for addresses on
        an ADMIN_EMAILS allowlist — but nothing proves the person signing up owns
        that address, so whoever registered it first became admin. Admin is now
        granted only by an operator, via `grant_admin` (scripts/make_admin.py),
        with an audit record (§3.2).
        """
        return UserRole.PHARMACIST if requested == "pharmacist" else UserRole.PATIENT

    async def register(self, payload: RegisterRequest) -> tuple[UserOut, SessionTokens]:
        """Create an account and start a session."""
        problem = password_problem(payload.password, email=payload.email, name=payload.name)
        if problem:
            raise AuthError(problem, status_code=422)

        email = self.users.normalise_email(payload.email)
        role = self.resolve_role(payload.role)

        try:
            user = await self.users.create(
                name=payload.name,
                email=email,
                password_hash=await off_loop(hash_password, payload.password),
                role=role,
                language=payload.language,
                pharmacy_name=payload.pharmacy_name,
                drug_license_number=payload.drug_license_number,
                pharmacy_address=payload.pharmacy_address,
            )
            await self.session.flush()
        except IntegrityError:
            await self.session.rollback()
            # Deliberately vague, and deliberately the same shape of answer a
            # successful-looking flow would give: a precise "email already
            # registered" confirms an account exists (§3.1).
            raise AuthError(
                "Could not create that account. Try signing in instead.", status_code=409
            ) from None

        tokens = await self._issue_session(user, family_id=uuid.uuid4())
        await self.session.commit()
        return to_user_out(user), tokens

    async def login(self, email: str, password: str) -> tuple[UserOut, SessionTokens]:
        """Verify credentials and start a session."""
        user = await self.users.get_by_email(email)

        # Evaluated unconditionally, before the branch: always spending the
        # Argon2 work keeps a missing account and a wrong password the same
        # cost. Short-circuiting makes response time an enumeration oracle,
        # which would defeat the generic message below.
        verified = await off_loop(
            verify_password_constant_time, password, user.password_hash if user else None
        )
        if user is None or not verified:
            raise AuthError(INVALID_CREDENTIALS, status_code=401)

        # Transparently upgrade a digest made with older Argon2 parameters.
        if needs_rehash(user.password_hash):
            user.password_hash = await off_loop(hash_password, password)

        tokens = await self._issue_session(user, family_id=uuid.uuid4())
        await self.session.commit()
        return to_user_out(user), tokens

    async def refresh(self, raw_token: str) -> tuple[UserOut, SessionTokens]:
        """Rotate a refresh token.

        Every use issues a new token and revokes the presented one. Replaying an
        already-revoked token revokes the entire family, on the assumption that
        a token was stolen and we cannot tell which holder is legitimate (§3.1).
        """
        stored = await self.tokens.get_by_hash(hash_refresh_token(raw_token))
        if stored is None:
            raise AuthError("Session expired. Please sign in again.", status_code=401)

        if stored.revoked_at is not None:
            await self.tokens.revoke_family(stored.family_id)
            await self.session.commit()
            raise AuthError("Session expired. Please sign in again.", status_code=401)

        expires_at = stored.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise AuthError("Session expired. Please sign in again.", status_code=401)

        user = await self.users.get_by_id(stored.user_id)
        if user is None:
            raise AuthError("Session expired. Please sign in again.", status_code=401)

        await self.tokens.revoke(stored)
        tokens = await self._issue_session(user, family_id=stored.family_id)
        await self.session.commit()
        return to_user_out(user), tokens

    async def logout(self, raw_token: str | None) -> None:
        """End a session server-side.

        Clearing the cookie alone is not logout (§3.1) — the refresh token stays
        valid until it is revoked here.
        """
        if not raw_token:
            return
        stored = await self.tokens.get_by_hash(hash_refresh_token(raw_token))
        if stored is not None:
            await self.tokens.revoke_family(stored.family_id)
            await self.session.commit()

    async def update_profile(self, user: User, patch: ProfilePatch) -> UserOut:
        """Apply a profile change. Role and email are not editable here (§3.2)."""
        if patch.name is not None:
            user.name = patch.name.strip()
        if patch.language is not None:
            user.language = patch.language
        if patch.notifications is not None:
            user.notify_email = patch.notifications.email
            user.notify_sms = patch.notifications.sms
        if patch.pharmacy is not None:
            if user.role is not UserRole.PHARMACIST:
                raise AuthError("Only a pharmacist account has pharmacy details.", status_code=403)
            user.pharmacy_name = patch.pharmacy.name
            user.drug_license_number = patch.pharmacy.license_number
            user.pharmacy_address = patch.pharmacy.address
        await self.session.commit()
        return to_user_out(user)

    async def change_password(self, user: User, current: str, new: str) -> None:
        """Change a password and end every other session."""
        if not await off_loop(verify_password, current, user.password_hash):
            raise AuthError("Current password is incorrect.", status_code=401)

        problem = password_problem(new, email=user.email, name=user.name)
        if problem:
            raise AuthError(problem, status_code=422)

        user.password_hash = await off_loop(hash_password, new)
        # A password change is the standard response to a suspected compromise,
        # so every existing session must die with it (§3.1) — and so must any
        # outstanding reset link, which would otherwise still work.
        await self.tokens.revoke_all_for_user(user.id)
        await self.resets.invalidate_all_for_user(user.id)
        await self.session.commit()

    async def request_password_reset(self, email: str) -> None:
        """Start a password reset. **Always succeeds, from the caller's view.**

        The endpoint returns 204 whether or not the address is registered. Doing
        anything else — a different status, a different message, or even a
        noticeably different response time — turns the form into an
        account-enumeration oracle (§3.1).

        So: no exception is raised for an unknown address, and delivery failure
        is swallowed by the mailer rather than surfacing.
        """
        user = await self.users.get_by_email(email)
        if user is None:
            return

        raw = generate_reset_token()
        await self.resets.create(
            user_id=user.id,
            token_hash=hash_reset_token(raw),
            expires_at=reset_expiry(),
        )
        await self.session.commit()

        minutes = settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        link = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/reset-password/{raw}"
        await mailer.send(
            to=user.email,
            subject="Reset your AushadhCheck password",
            body=(
                f"Hello {user.name},\n\n"
                "Someone asked to reset the password for your AushadhCheck account.\n"
                f"Open this link within {minutes} minutes to choose a new one:\n\n"
                f"{link}\n\n"
                "The link can be used once. If you did not ask for this, you can "
                "ignore this email — your password has not changed.\n"
            ),
        )

    async def reset_password(self, raw_token: str, new_password: str) -> None:
        """Complete a reset.

        The token must exist, be unused, and be unexpired. Every failure gives
        the same message: which of the three failed is not the user's business
        and telling them narrows a guess.
        """
        invalid = AuthError("This reset link is no longer valid.", status_code=400)

        stored = await self.resets.get_by_hash(hash_reset_token(raw_token))
        if stored is None or stored.used_at is not None:
            raise invalid

        expires_at = stored.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise invalid

        user = await self.users.get_by_id(stored.user_id)
        if user is None:
            raise invalid

        problem = password_problem(new_password, email=user.email, name=user.name)
        if problem:
            raise AuthError(problem, status_code=422)

        user.password_hash = await off_loop(hash_password, new_password)
        await self.resets.mark_used(stored)
        # Any OTHER outstanding link dies too — whoever triggered an earlier
        # request must not keep a way back in after the owner recovers.
        await self.resets.invalidate_all_for_user(user.id)
        # And every existing session: a reset is the standard response to a
        # suspected compromise, so the attacker's session must end with it.
        await self.tokens.revoke_all_for_user(user.id)
        await self.session.commit()

    async def _issue_session(self, user: User, *, family_id: uuid.UUID) -> SessionTokens:
        """Mint an access/refresh pair and record the refresh token server-side."""
        raw_refresh = generate_refresh_token()
        await self.tokens.create(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            family_id=family_id,
            expires_at=refresh_expiry(),
        )
        return SessionTokens(
            access_token=create_access_token(user.id, user.role.value),
            refresh_token=raw_refresh,
        )


async def grant_admin(session: AsyncSession, email: str) -> bool:
    """Promote an existing account to admin, with an audit record (§3.2, §3.11).

    The only way an account becomes admin. Run by an operator with database
    access (scripts/make_admin.py) — that access is the proof of authority a
    sign-up form cannot provide. Does not commit. False if no such account.
    """
    users = UserRepository(session)
    user = await users.get_by_email(users.normalise_email(email))
    if user is None:
        return False
    if user.role is UserRole.ADMIN:
        return True
    before = user.role.value
    user.role = UserRole.ADMIN
    await AuditRepository(session).record(
        actor_id=None,
        actor_role="operator",
        action="user.role_change",
        entity_type="user",
        entity_id=user.id,
        before={"role": before},
        after={"role": UserRole.ADMIN.value},
        note="granted by an operator via scripts/make_admin.py",
    )
    await session.flush()
    return True
