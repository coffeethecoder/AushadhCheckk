"""Pydantic schemas for DPDP data export and account deletion (§3.9).

These are obligations under India's Digital Personal Data Protection Act 2023,
not features. Scan history reveals what medicines a person takes, which is the
most sensitive thing this system holds — so the export has to be *complete*, and
the deletion has to be real.
"""

import uuid
from datetime import datetime

from app.schemas.verification import CamelModel, VerificationVerdict


class ExportedProfile(CamelModel):
    """The account itself.

    Deliberately absent: `password_hash`, refresh-token hashes and reset-token
    hashes. "Everything we hold about you" and "every column in your rows" are
    not the same thing — a credential digest in a file the user downloads,
    mails to themselves, or hands to support is a liability we would be
    creating, not a right we would be honouring.
    """

    id: uuid.UUID
    name: str
    email: str
    role: str
    language: str
    notify_email: bool
    notify_sms: bool
    pharmacy_name: str | None = None
    drug_license_number: str | None = None
    pharmacy_address: str | None = None
    created_at: datetime | None = None


class ExportedScan(CamelModel):
    """One verification the user ran, exactly as it was recorded."""

    id: uuid.UUID
    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    verdict: VerificationVerdict
    verified_at: datetime


class ExportedMonitoredBatch(CamelModel):
    """One batch the user has under watch in the backward channel."""

    batch_number: str
    drug_name: str | None = None
    manufacturer: str | None = None
    enrolled_at: datetime


class ExportedAlert(CamelModel):
    """One notification delivered to the user.

    Dismissed alerts are included. Dismissing hides a row from the inbox; it
    does not mean we stopped holding it, and an export that quietly omitted
    them would be inaccurate about what we store.
    """

    id: uuid.UUID
    batch_number: str
    drug_name: str
    manufacturer: str
    nsq_reason: str
    alert_published_at: datetime
    notified_at: datetime
    read: bool
    dismissed: bool


class AccountExport(CamelModel):
    """Everything held about one account, as a downloadable document.

    `truncated` is not decoration. The per-collection caps below stop a single
    request materialising an unbounded result set, and if one is ever reached
    the export must say so rather than presenting a partial file as complete.
    """

    exported_at: datetime
    account: ExportedProfile
    scans: list[ExportedScan]
    monitored_batches: list[ExportedMonitoredBatch]
    alerts: list[ExportedAlert]
    truncated: bool = False
    notice: str


class DeleteAccountRequest(CamelModel):
    """Password re-confirmation for an irreversible action.

    The session cookie alone is not enough here: an unattended logged-in browser
    should not be one click away from destroying someone's data.
    """

    password: str
