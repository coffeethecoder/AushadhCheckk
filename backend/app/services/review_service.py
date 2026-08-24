"""Review queue: the human gate in front of the registry (Invariant I3).

Nothing enters the registry unvalidated. Rows that fail schema validation land
here, and **every LLM-extracted row lands here regardless of confidence** — a
confident LLM extraction is still an LLM extraction, and a prompt injection
buried in a CDSCO PDF is precisely the case where the model would be confident.

That is what makes I3 a control rather than a hope: a poisoned row cannot reach
the registry without a person reading the verbatim source lines beside it.

Every decision writes an immutable audit record (§3.11) in the same transaction
as the decision itself, so an action and its trail land together or not at all.
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from app.core.normalization import parse_date_flexible
from app.models.review import ExtractionMethod, FailureReason, ReviewQueueItem, ReviewStatus
from app.models.user import User
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.review_repo import AuditRepository, ReviewRepository
from app.schemas.review import (
    AuditEntryOut,
    AuditResults,
    ReviewDraft,
    ReviewItemOut,
    ReviewResults,
)


class ReviewService:
    """List, approve and reject queued rows."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.queue = ReviewRepository(session)
        self.audit = AuditRepository(session)
        self.medicines = MedicineRepository(session)
        self.manufacturers = ManufacturerRepository(session)
        self.batches = BatchRepository(session)
        self.alerts = AlertRepository(session)

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    async def search(
        self,
        *,
        status: str | None = ReviewStatus.PENDING.value,
        q: str | None = None,
        ingest_run: str | None = None,
        sort: str = "oldest",
        page: int = 1,
        limit: int = 20,
    ) -> ReviewResults:
        """One page of the queue, plus the pending depth for the header."""
        rows, total = await self.queue.search(
            status=status, q=q, ingest_run=ingest_run, sort=sort, page=page, limit=limit
        )
        return ReviewResults(
            results=[self._to_out(row) for row in rows],
            total=total,
            page=page,
            limit=limit,
            pending_total=await self.queue.count_pending(),
        )

    async def audit_trail(
        self, *, action: str | None = None, page: int = 1, limit: int = 50
    ) -> AuditResults:
        """The immutable record of privileged actions."""
        rows, total = await self.audit.recent(action=action, page=page, limit=limit)
        return AuditResults(
            results=[AuditEntryOut.model_validate(row, from_attributes=True) for row in rows],
            total=total,
            page=page,
            limit=limit,
        )

    # ------------------------------------------------------------------
    # Enqueue — the only way rows arrive
    # ------------------------------------------------------------------

    async def enqueue(
        self,
        *,
        ingest_run: str,
        source_document: str,
        source_id: uuid.UUID | None,
        failure_reason: FailureReason,
        extraction: ExtractionMethod = ExtractionMethod.DETERMINISTIC,
        confidence: float | None = None,
        draft: ReviewDraft,
        raw_lines: list[str] | None = None,
        source_page: int | None = None,
    ) -> ReviewQueueItem:
        """Queue one row for human review. Does not commit."""
        return await self.queue.enqueue(
            ingest_run=ingest_run[:64],
            source_document=source_document[:255],
            source_id=source_id,
            source_page=source_page,
            failure_reason=failure_reason.value,
            extraction_method=extraction.value,
            confidence=confidence,
            draft_drug_name=draft.drug_name,
            draft_batch_no=draft.batch_no,
            draft_manufacturer=draft.manufacturer,
            draft_alert_type=draft.alert_type,
            draft_authority=draft.authority,
            draft_month=draft.month,
            # Cap the stored evidence: these are lines from a document we did not
            # author, and an unbounded list is a storage vector.
            raw_lines=[line[:500] for line in (raw_lines or [])[:40]],
        )

    # ------------------------------------------------------------------
    # Deciding
    # ------------------------------------------------------------------

    async def approve(
        self, item_id: uuid.UUID, actor: User, draft: ReviewDraft | None = None
    ) -> ReviewItemOut:
        """Commit a queued row into the registry.

        The reviewer's corrected draft wins over what the parser produced — that
        is the purpose of the screen. The committed row goes through the same
        `get_or_create` repositories as an ordinary ingest, so normalisation and
        the uniqueness rules are identical whichever path a record arrives by.
        """
        item = await self._pending(item_id)
        before = self._snapshot(item)

        merged = self._merge(item, draft)
        if not merged.batch_no or not merged.drug_name or not merged.manufacturer:
            raise InvalidInputError(
                "A batch number, medicine and manufacturer are all required before this "
                "row can be committed."
            )
        if item.source_id is None:
            # Invariant I7: every registry record traces to a source document.
            # A row with no source cannot be committed, however good it looks.
            raise InvalidInputError(
                "This row has no source document, so it cannot be added to the registry."
            )

        medicine, _ = await self.medicines.get_or_create(brand_name=merged.drug_name)
        manufacturer, _ = await self.manufacturers.get_or_create(name=merged.manufacturer)
        batch, _ = await self.batches.get_or_create(
            batch_number=merged.batch_no,
            medicine_id=medicine.id,
            manufacturer_id=manufacturer.id,
        )
        alert, _ = await self.alerts.get_or_create(
            batch_id=batch.id,
            source_id=item.source_id,
            drug_name_reported=merged.drug_name,
            manufacturer_reported=merged.manufacturer,
            nsq_reason=merged.alert_type or "Not stated",
            # Falls back to the source's own ingest date rather than inventing
            # one — a fabricated alert date is worse than an approximate one.
            alert_date=parse_date_flexible(merged.month or "")
            or (item.source.ingested_at.date() if item.source else None)
            or item.created_at.date(),
            testing_lab=merged.authority,
            source_page=item.source_page,
        )

        edited = draft is not None and self._snapshot_draft(merged) != before["draft"]
        await self.queue.resolve(
            item,
            status=ReviewStatus.APPROVED,
            actor_id=actor.id,
            resolved_via="edited" if edited else "approved",
            committed_alert_id=alert.id,
        )
        await self.audit.record(
            actor_id=actor.id,
            actor_role=actor.role.value,
            action="review.approve",
            entity_type="review_queue_item",
            entity_id=item.id,
            before=before,
            after=self._snapshot(item) | {"committed_alert_id": str(alert.id)},
            note="Committed to registry" + (" with reviewer edits" if edited else ""),
        )
        await self.session.commit()
        return self._to_out(item)

    async def reject(self, item_id: uuid.UUID, actor: User, reason: str) -> ReviewItemOut:
        """Reject a queued row. Nothing reaches the registry."""
        item = await self._pending(item_id)
        before = self._snapshot(item)

        await self.queue.resolve(
            item,
            status=ReviewStatus.REJECTED,
            actor_id=actor.id,
            resolved_via="rejected",
            reject_reason=reason.strip()[:255],
        )
        await self.audit.record(
            actor_id=actor.id,
            actor_role=actor.role.value,
            action="review.reject",
            entity_type="review_queue_item",
            entity_id=item.id,
            before=before,
            after=self._snapshot(item),
            note=reason.strip()[:255],
        )
        await self.session.commit()
        return self._to_out(item)

    # ------------------------------------------------------------------

    async def _pending(self, item_id: uuid.UUID) -> ReviewQueueItem:
        """Fetch a row that is still awaiting a decision."""
        item = await self.queue.get(item_id)
        if item is None:
            raise NotFoundError("Queue item not found")
        if item.status != ReviewStatus.PENDING.value:
            # 409 rather than a silent second decision: two admins working the
            # queue at once must not be able to overwrite each other's call.
            raise ConflictError(f"This row was already {item.status}.")
        return item

    @staticmethod
    def _merge(item: ReviewQueueItem, draft: ReviewDraft | None) -> ReviewDraft:
        """The reviewer's draft where supplied, the stored one otherwise."""
        stored = ReviewDraft(
            drug_name=item.draft_drug_name,
            batch_no=item.draft_batch_no,
            manufacturer=item.draft_manufacturer,
            alert_type=item.draft_alert_type,
            authority=item.draft_authority,
            month=item.draft_month,
        )
        if draft is None:
            return stored
        merged = stored.model_dump()
        merged.update({k: v for k, v in draft.model_dump().items() if v is not None})
        return ReviewDraft(**merged)

    @staticmethod
    def _snapshot_draft(draft: ReviewDraft) -> dict[str, Any]:
        return draft.model_dump(mode="json")

    @classmethod
    def _snapshot(cls, item: ReviewQueueItem) -> dict[str, Any]:
        """Before/after state for the audit record.

        Deliberately excludes `raw_lines`: they are unchanged by any decision and
        would bloat every audit row with document text.
        """
        return {
            "status": item.status,
            "reject_reason": item.reject_reason,
            "resolved_via": item.resolved_via,
            "draft": {
                "drug_name": item.draft_drug_name,
                "batch_no": item.draft_batch_no,
                "manufacturer": item.draft_manufacturer,
                "alert_type": item.draft_alert_type,
                "authority": item.draft_authority,
                "month": item.draft_month,
            },
        }

    @staticmethod
    def _to_out(item: ReviewQueueItem) -> ReviewItemOut:
        """Map a queued row to the admin UI's `QueueItem`."""
        return ReviewItemOut(
            id=item.id,
            ingest_run=item.ingest_run,
            source_pdf=item.source_document,
            page=item.source_page,
            failure_reason=FailureReason(item.failure_reason),
            extraction=ExtractionMethod(item.extraction_method),
            confidence=item.confidence,
            status=ReviewStatus(item.status),
            reject_reason=item.reject_reason,
            resolved_via=item.resolved_via,
            resolved_at=item.resolved_at,
            committed_alert_id=item.committed_alert_id,
            draft=ReviewDraft(
                drug_name=item.draft_drug_name,
                batch_no=item.draft_batch_no,
                manufacturer=item.draft_manufacturer,
                alert_type=item.draft_alert_type,
                authority=item.draft_authority,
                month=item.draft_month,
            ),
            raw=list(item.raw_lines or []),
            created_at=item.created_at,
        )
