"""Pydantic schemas for the review queue and audit trail (Invariant I3, §3.11)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.models.review import ExtractionMethod, FailureReason, ReviewStatus
from app.schemas.verification import CamelModel

# Registry column widths. Capped here as well as in the database so an
# over-long value is a 422 at the edge rather than a truncation error (§3.3).
DRUG_MAX = 255
BATCH_MAX = 100
NAME_MAX = 255


class ReviewDraft(CamelModel):
    """The editable structured row an admin approves or rejects.

    Every field is optional because that is the point of the queue: a row lands
    here precisely when something could not be read. The service enforces what
    approval requires — a draft missing a batch number cannot be committed.
    """

    drug_name: str | None = Field(default=None, max_length=DRUG_MAX)
    batch_no: str | None = Field(default=None, max_length=BATCH_MAX)
    manufacturer: str | None = Field(default=None, max_length=NAME_MAX)
    alert_type: str | None = Field(default=None, max_length=NAME_MAX)
    authority: str | None = Field(default=None, max_length=NAME_MAX)
    month: str | None = Field(default=None, max_length=50)


class ReviewItemOut(CamelModel):
    """One queued row, matching the admin UI's `QueueItem`."""

    id: uuid.UUID
    ingest_run: str
    source_pdf: str
    page: int | None = None
    failure_reason: FailureReason
    extraction: ExtractionMethod
    confidence: float | None = None
    status: ReviewStatus
    reject_reason: str | None = None
    resolved_via: str | None = None
    resolved_at: datetime | None = None
    # The registry record an approval produced, so the UI can link straight to
    # it. Null for pending and rejected rows.
    committed_alert_id: uuid.UUID | None = None
    draft: ReviewDraft
    # Verbatim source lines. Displayed to a reviewer as DATA — nothing
    # interprets them, and nothing derived from them reaches a prompt (§3.6).
    raw: list[str] = Field(default_factory=list)
    created_at: datetime


class ReviewResults(CamelModel):
    """A page of the queue."""

    results: list[ReviewItemOut]
    total: int
    page: int
    limit: int
    pending_total: int


class ApproveRequest(CamelModel):
    """Approve a queued row, optionally with reviewer corrections.

    The draft is sent back because the reviewer may have fixed what the parser
    got wrong — that is the entire purpose of the screen. Omitting it approves
    the row as stored.
    """

    draft: ReviewDraft | None = None


class RejectRequest(CamelModel):
    """Reject a queued row.

    A reason is required. A rejection with no recorded reason is indistinguishable
    later from a mistake, and this queue is the audit surface for what did *not*
    make it into the registry.
    """

    reason: str = Field(min_length=1, max_length=255)


class AuditEntryOut(CamelModel):
    """One immutable record of a privileged action (§3.11).

    `actor_id` is null when the account has since been deleted; `actor_role`
    survives. The record of what happened to the registry outlives the identity
    of who did it — see the note on the `AuditLog` model.
    """

    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None = None
    note: str | None = None
    created_at: datetime


class AuditResults(CamelModel):
    """A page of the audit trail."""

    results: list[AuditEntryOut]
    total: int
    page: int
    limit: int


ReviewSort = Literal["oldest", "newest", "confidence"]
ReviewStatusFilter = Literal["pending", "approved", "rejected", "all"]
