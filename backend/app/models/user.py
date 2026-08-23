"""User account and refresh-token ORM models (CLAUDE.md §3.1, §3.2)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    pass


class UserRole(StrEnum):
    """Account roles. There is no implicit privilege inheritance (§3.2)."""

    PATIENT = "patient"
    PHARMACIST = "pharmacist"
    ADMIN = "admin"


class User(Base, TimestampMixin):
    """A registered account.

    Deliberately minimal (§3.9): no date of birth, no personal address, no
    location. The only address stored is a pharmacy's business address, which is
    a business record rather than personal data.
    """

    __tablename__ = "users"
    __table_args__ = (
        # Second line of defence behind the Pydantic validation: a pharmacist row
        # without its business details should not be representable (§3.3).
        CheckConstraint(
            "role <> 'pharmacist' OR ("
            "pharmacy_name IS NOT NULL AND drug_license_number IS NOT NULL"
            ")",
            name="ck_pharmacist_has_business_details",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Stored lowercased so uniqueness is case-insensitive without citext.
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    # Argon2id digest. Never the password, never a reversible form of it.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=UserRole.PATIENT,
        index=True,
    )
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")

    notify_email: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_sms: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Pharmacist-only. A business address, never a person's home (§3.9).
    pharmacy_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    drug_license_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pharmacy_address: Mapped[str | None] = mapped_column(Text, nullable=True)

    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        "RefreshToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        # No email here — repr output lands in logs (§3.9).
        return f"<User(id={self.id}, role='{self.role}')>"


class RefreshToken(Base):
    """A server-side refresh token, so logout can actually revoke a session.

    Rotation (§3.1): every use issues a new token and revokes the old one. All
    tokens issued from one login share a `family_id`; if a already-revoked token
    is presented again — the signature of a stolen token being replayed — the
    entire family is revoked and the user must sign in again.

    Only the SHA-256 of the token is stored. A database leak therefore does not
    hand out usable sessions.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="refresh_tokens")

    def __repr__(self) -> str:
        return f"<RefreshToken(id={self.id}, revoked={self.revoked_at is not None})>"


class PasswordResetToken(Base):
    """A single-use password reset token (CLAUDE.md §3.1).

    Only the SHA-256 of the token is stored, so a database leak does not hand
    out password resets. The raw value exists exactly once, in the email.

    Invalidated on use *and* on any password change: someone who has just
    regained control of an account must not leave a live reset link behind them
    for whoever triggered the previous request.
    """

    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="password_reset_tokens")

    def __repr__(self) -> str:
        return f"<PasswordResetToken(id={self.id}, used={self.used_at is not None})>"
