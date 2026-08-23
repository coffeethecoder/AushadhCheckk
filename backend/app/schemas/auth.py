"""Pydantic schemas for authentication (CLAUDE.md §3.1, §3.2)."""

import uuid
from typing import Literal, Self

from pydantic import EmailStr, Field, model_validator

from app.models.user import UserRole
from app.schemas.verification import CamelModel


class NotificationPreferences(CamelModel):
    """Delivery channels for backward-channel alerts."""

    email: bool = True
    sms: bool = False


class PharmacyDetails(CamelModel):
    """Pharmacist-only. A business address — never a person's (§3.9)."""

    name: str
    license_number: str
    address: str | None = None


class UserOut(CamelModel):
    """The session payload. Mirrors `User` in frontend/src/api/types.ts.

    Note what is absent: no password hash, no token, no internal flags.
    """

    id: uuid.UUID
    name: str
    email: EmailStr
    role: UserRole
    language: str
    notifications: NotificationPreferences
    pharmacy: PharmacyDetails | None = None


class LoginRequest(CamelModel):
    """Credentials. Length caps keep an oversized body away from the hasher."""

    email: EmailStr = Field(..., max_length=255)
    password: str = Field(..., max_length=256)


class RegisterRequest(CamelModel):
    """New account.

    `role` is `Literal["patient", "pharmacist"]`, so a request claiming `admin`
    is rejected outright with a 422 rather than silently downgraded — the client
    must never be able to believe it succeeded (§3.2, api-contract.md). Admin is
    granted server-side from an allowlist and never from this field.
    """

    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr = Field(..., max_length=255)
    password: str = Field(..., max_length=256)
    language: str = Field(default="en", max_length=8)
    role: Literal["patient", "pharmacist"] = "patient"

    pharmacy_name: str | None = Field(default=None, max_length=255)
    drug_license_number: str | None = Field(default=None, max_length=100)
    pharmacy_address: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _pharmacist_needs_business_details(self) -> Self:
        """A pharmacist account without its licence details is not usable."""
        if self.role == "pharmacist" and not (self.pharmacy_name and self.drug_license_number):
            raise ValueError(
                "Pharmacy name and drug licence number are required for a pharmacist account."
            )
        return self


class ProfilePatch(CamelModel):
    """Editable profile fields.

    `role` and `email` are deliberately absent: a role change happens only
    through an admin action with an audit record (§3.2).
    """

    name: str | None = Field(default=None, min_length=1, max_length=120)
    language: str | None = Field(default=None, max_length=8)
    notifications: NotificationPreferences | None = None
    pharmacy: PharmacyDetails | None = None


class ChangePasswordRequest(CamelModel):
    """Requires the current password: otherwise a hijacked session could lock
    the real owner out silently."""

    current_password: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=256)


class ForgotPasswordRequest(CamelModel):
    """Request a reset link. Always answered identically (§3.1)."""

    email: EmailStr = Field(..., max_length=255)


class ResetPasswordRequest(CamelModel):
    """Complete a reset with the token from the emailed link."""

    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., max_length=256)
