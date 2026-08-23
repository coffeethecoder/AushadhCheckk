"""Pydantic schemas for the backward channel (P9)."""

import uuid
from datetime import datetime

from app.schemas.verification import CamelModel


class UserAlertOut(CamelModel):
    """One delivered notification, as the frontend's `UserAlert`.

    `batch_id` is the published alert's id — the same id `GET /batches/{id}`
    accepts — so a notification opens the full registry record with its
    provenance rather than a summary we retyped (Invariant I7).
    """

    id: uuid.UUID
    scan_id: uuid.UUID | None = None
    batch_id: uuid.UUID
    drug_name: str
    batch_number: str
    manufacturer: str
    nsq_reason: str
    alert_published_at: datetime
    notified_at: datetime
    read: bool = False


class UnreadCount(CamelModel):
    """Header-bell count. Answers 0 for a guest rather than 401."""

    count: int = 0


class MonitorEnrolment(CamelModel):
    """Result of enrolling a batch in the backward channel."""

    enrolled: bool = True
