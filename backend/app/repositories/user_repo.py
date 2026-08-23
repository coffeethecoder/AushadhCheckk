"""Repository for user accounts and refresh tokens."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import PasswordResetToken, RefreshToken, User, UserRole


class UserRepository:
    """Data access layer for accounts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def normalise_email(email: str) -> str:
        """Emails are stored and compared lowercased, so uniqueness is
        case-insensitive without a citext extension."""
        return email.strip().lower()

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch an account by primary key."""
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Fetch an account by address. Returns None rather than raising, so the
        caller can give one generic failure message either way (§3.1)."""
        stmt = select(User).where(User.email == self.normalise_email(email))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        name: str,
        email: str,
        password_hash: str,
        role: UserRole,
        language: str = "en",
        pharmacy_name: str | None = None,
        drug_license_number: str | None = None,
        pharmacy_address: str | None = None,
    ) -> User:
        """Persist a new account."""
        user = User(
            name=name.strip(),
            email=self.normalise_email(email),
            password_hash=password_hash,
            role=role,
            language=language,
            pharmacy_name=pharmacy_name,
            drug_license_number=drug_license_number,
            pharmacy_address=pharmacy_address,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def delete(self, user_id: uuid.UUID) -> bool:
        """Erase an account and everything hanging off it (§3.9, DPDP).

        A real delete, not a soft one. Every table referencing `users.id` is
        declared ON DELETE CASCADE, so this one statement takes the scan
        history, monitored batches, delivered alerts, refresh tokens and reset
        tokens with it. That is the point: a "deleted" flag on a row that still
        holds someone's medicine history is not deletion, and would not be one
        under the Act either.

        Nothing anonymised is retained. There is a real argument for keeping
        aggregate scan counts, but a verification row carries the batch number
        and timestamp, and that is re-identifiable against a person's own
        records. If aggregates are wanted later they must be computed and stored
        as aggregates, never as retained rows.
        """
        result = await self.session.execute(delete(User).where(User.id == user_id))
        return bool(result.rowcount)


class RefreshTokenRepository:
    """Data access layer for server-side refresh tokens (§3.1)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        family_id: uuid.UUID,
        expires_at: datetime,
    ) -> RefreshToken:
        """Store a newly issued token."""
        token = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            family_id=family_id,
            expires_at=expires_at,
        )
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Look a token up by its stored digest."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke(self, token: RefreshToken) -> None:
        """Mark one token spent."""
        token.revoked_at = datetime.now(UTC)
        await self.session.flush()

    async def revoke_family(self, family_id: uuid.UUID) -> int:
        """Revoke every token descended from one login.

        Called when an already-revoked token is presented again — the signature
        of a stolen token being replayed. Both the thief's and the victim's
        sessions die, and the victim must sign in again (§3.1).
        """
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def revoke_all_for_user(self, user_id: uuid.UUID) -> int:
        """Revoke every live session for an account, e.g. on password change."""
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)


class PasswordResetRepository:
    """Data access layer for password reset tokens (§3.1)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> PasswordResetToken:
        """Store a newly issued reset token."""
        token = PasswordResetToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        """Look a reset token up by its stored digest."""
        stmt = select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def mark_used(self, token: PasswordResetToken) -> None:
        """Spend a token. Single-use is the whole point (§3.1)."""
        token.used_at = datetime.now(UTC)
        await self.session.flush()

    async def invalidate_all_for_user(self, user_id: uuid.UUID) -> int:
        """Kill every outstanding reset token for an account.

        Called on any password change, so a link requested by whoever previously
        had access cannot still be redeemed after the owner recovers.
        """
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)
