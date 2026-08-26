"""Deterministic CDSCO batch verification service."""

import time
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.normalization import (
    is_searchable_batch,
    normalize_batch_number,
    normalize_drug_name,
    normalize_manufacturer_name,
)
from app.models.cdsco_alert import CDSCOAlert
from app.models.verification_log import VerificationLog
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.scan_repo import ScanRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.verification import (
    BatchRecordOut,
    Coverage,
    DrugProfile,
    ManufacturerProfile,
    PackagingAnalysis,
    PackagingEvidence,
    RecordSource,
    ScanHistoryItem,
    ScanHistoryResults,
    ScanSummary,
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
)
from app.services.alert_service import AlertService
from app.services.explain_service import ExplainService
from app.services.packaging_service import PackagingService
from app.services.profile_service import ProfileService


def _as_datetime(value: date | None) -> datetime | None:
    """Widen a date column to the ISO-8601 UTC datetime the API contract uses."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


class VerificationService:
    """Service executing deterministic exact lookups against the CDSCO batch registry."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.batch_repo = BatchRepository(session)
        self.alert_repo = AlertRepository(session)
        self.source_repo = SourceRepository(session)
        self.scan_repo = ScanRepository(session)
        self.profiles = ProfileService(session)
        self.alerts = AlertService(session)
        self.explanations = ExplainService(session)
        self.packaging = PackagingService(session)

    async def verify(
        self,
        request: VerificationRequest | dict[str, Any] | str,
        user_id: uuid.UUID | None = None,
    ) -> VerificationResponse:
        """Verify a medicine batch deterministically against official CDSCO records.

        Invariant I1: the verdict is an exact registry lookup. No model output,
        similarity score or LLM result reaches it.

        Verdicts (Invariant I2, Work Breakdown §444-445):
        - `recalled`: exact batch match carrying one or more published alerts.
        - `no_alert_on_record`: search completed, no published alert found. This
          covers both "batch is in the registry with no alerts" and "batch not
          matched" — neither is a statement that the medicine is safe.
        - `not_in_registry`: batch number empty or unparseable, so no search
          was possible.
        """
        start_time = time.perf_counter()
        now = datetime.now(UTC)

        raw_batch, raw_drug, raw_mfg, ocr_conf = self._unpack(request)
        # Only present when the scan came from a photo. Manual entry has no
        # packaging to examine, which is what keeps `packaging` null there.
        raw_text, mfg_date, exp_date, evidence = self._packaging_inputs(request)

        # 1. Input normalisation.
        norm_batch = normalize_batch_number(str(raw_batch) if raw_batch else "")
        norm_drug = normalize_drug_name(str(raw_drug)) if raw_drug else None
        norm_mfg = normalize_manufacturer_name(str(raw_mfg)) if raw_mfg else None

        registry_updated_at = await self.source_repo.latest_ingested_at()

        # 2. Unusable input — no search was possible, so this is NOT_IN_REGISTRY
        #    rather than a claim about the medicine. Covers both an empty batch
        #    and a nonsensical one like "---" (Work Breakdown §445): reporting
        #    "checked against 6,364 records" for a string of hyphens would imply
        #    a search that never meaningfully happened.
        if not norm_batch or not is_searchable_batch(norm_batch):
            return await self._respond(
                verdict=VerificationVerdict.NOT_IN_REGISTRY,
                batch_number=str(raw_batch) if raw_batch is not None else "",
                drug_name=norm_drug,
                manufacturer=norm_mfg,
                ocr_confidence=ocr_conf,
                matched_batch_id=None,
                matched_record=None,
                coverage=None,
                registry_updated_at=registry_updated_at,
                now=now,
                start_time=start_time,
                user_id=user_id,
                raw_text=raw_text,
                mfg_date=mfg_date,
                exp_date=exp_date,
                evidence=evidence,
            )

        # 3. Deterministic exact batch lookup.
        matched_batches = await self.batch_repo.find_by_batch_number(norm_batch)

        if not matched_batches:
            # Searched and found nothing. State B — enriched, never reassuring.
            # Zones 2 and 3 come back in the SAME response so the <2s claim
            # survives the enrichment (Round2 §"Response shape change").
            return await self._respond(
                verdict=VerificationVerdict.NO_ALERT_ON_RECORD,
                batch_number=norm_batch,
                drug_name=norm_drug,
                manufacturer=norm_mfg,
                ocr_confidence=ocr_conf,
                matched_batch_id=None,
                matched_record=None,
                coverage=await self._coverage(),
                manufacturer_profile=await self.profiles.manufacturer_profile(
                    norm_mfg or ""
                ),
                drug_profile=await self.profiles.drug_profile(norm_drug or ""),
                registry_updated_at=registry_updated_at,
                now=now,
                start_time=start_time,
                user_id=user_id,
                raw_text=raw_text,
                mfg_date=mfg_date,
                exp_date=exp_date,
                evidence=evidence,
            )

        # 4. Resolve the best matching batch and its published alerts.
        primary_batch = matched_batches[0]
        if len(matched_batches) > 1:
            for b in matched_batches:
                if (
                    norm_drug
                    and b.medicine
                    and norm_drug in b.medicine.brand_name.upper()
                ):
                    primary_batch = b
                    break
                if (
                    norm_mfg
                    and b.manufacturer
                    and norm_mfg in b.manufacturer.name.upper()
                ):
                    primary_batch = b
                    break

        alerts = await self.alert_repo.find_alerts_for_batch(primary_batch.id)

        brand_name = (
            primary_batch.medicine.brand_name if primary_batch.medicine else None
        )
        manufacturer_name = (
            primary_batch.manufacturer.name if primary_batch.manufacturer else None
        )

        if alerts:
            return await self._respond(
                verdict=VerificationVerdict.RECALLED,
                batch_number=norm_batch,
                drug_name=brand_name,
                manufacturer=manufacturer_name,
                ocr_confidence=ocr_conf,
                matched_batch_id=primary_batch.id,
                matched_record=self._to_record(alerts[0], norm_batch),
                plain_language_reason=await self._explain(alerts[0].nsq_reason),
                coverage=None,
                registry_updated_at=registry_updated_at,
                now=now,
                start_time=start_time,
                user_id=user_id,
                raw_text=raw_text,
                mfg_date=mfg_date,
                exp_date=exp_date,
                evidence=evidence,
            )

        # Batch is known but carries no published alert — still State B. Here we
        # know the manufacturer and medicine from the matched batch, so both
        # history zones can be populated even though this batch is unflagged.
        return await self._respond(
            verdict=VerificationVerdict.NO_ALERT_ON_RECORD,
            batch_number=norm_batch,
            drug_name=brand_name,
            manufacturer=manufacturer_name,
            ocr_confidence=ocr_conf,
            matched_batch_id=primary_batch.id,
            matched_record=None,
            coverage=await self._coverage(),
            manufacturer_profile=await self.profiles.manufacturer_profile(
                manufacturer_name or ""
            ),
            drug_profile=await self.profiles.drug_profile(brand_name or ""),
            registry_updated_at=registry_updated_at,
            now=now,
            start_time=start_time,
            user_id=user_id,
            raw_text=raw_text,
            mfg_date=mfg_date,
            exp_date=exp_date,
            evidence=evidence,
        )

    async def get_scan(
        self, scan_id: uuid.UUID, user_id: uuid.UUID | None = None
    ) -> VerificationResponse | None:
        """Rebuild a stored verification for `GET /scan/{id}`.

        The audit log records the verdict that was served, so the result a user
        revisits is the one they were originally shown — it is never recomputed
        against a registry that may have changed since.

        Owner-filtered in the same query (§3.2): another user's scan returns None
        and the router answers 404, which does not confirm the row exists.
        """
        log = await self.scan_repo.get_by_id(scan_id, user_id)
        if log is None:
            return None

        verdict = VerificationVerdict(log.verdict)

        matched_record = None
        plain_language_reason = None
        if log.matched_batch_id is not None and verdict is VerificationVerdict.RECALLED:
            alerts = await self.alert_repo.find_alerts_for_batch(log.matched_batch_id)
            if alerts:
                matched_record = self._to_record(alerts[0], log.batch_input)
                plain_language_reason = await self._explain(alerts[0].nsq_reason)

        is_state_b = verdict is VerificationVerdict.NO_ALERT_ON_RECORD
        coverage = await self._coverage() if is_state_b else None

        # Rebuild the history zones so revisiting a scan shows the same screen.
        # These reflect the registry as it stands *now*, which is the honest
        # reading: a manufacturer's record can grow after your scan.
        manufacturer_profile = (
            await self.profiles.manufacturer_profile(log.manufacturer_input or "")
            if is_state_b
            else None
        )
        drug_profile = (
            await self.profiles.drug_profile(log.drug_input or "")
            if is_state_b
            else None
        )

        return VerificationResponse(
            id=log.id,
            verdict=verdict,
            batch_number=log.batch_input,
            drug_name=log.drug_input,
            manufacturer=log.manufacturer_input,
            verified_at=log.created_at,
            # The measurement taken when this scan actually ran — not a re-timing
            # of the replay, which would be meaningless.
            latency_ms=log.latency_ms or 0.0,
            registry_updated_at=await self.source_repo.latest_ingested_at(),
            matched_record=matched_record,
            plain_language_reason=plain_language_reason,
            coverage=coverage,
            manufacturer_profile=manufacturer_profile,
            drug_profile=drug_profile,
            # Replayed from the row, not recomputed: the OCR text and image
            # measurements these came from existed only during the scan.
            packaging=(
                PackagingAnalysis.model_validate(log.packaging)
                if log.packaging
                else None
            ),
            monitoring=await self.alerts.monitoring_state(user_id, log.batch_input),
        )

    async def history(
        self,
        user_id: uuid.UUID,
        *,
        q: str | None = None,
        verdict: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> ScanHistoryResults:
        """One page of the signed-in user's own scans (P8)."""
        rows, total = await self.scan_repo.history(
            user_id,
            q=q,
            verdict=verdict,
            date_from=date_from,
            date_to=date_to,
            page=page,
            limit=limit,
        )
        return ScanHistoryResults(
            results=[
                ScanHistoryItem(
                    id=row.id,
                    verdict=VerificationVerdict(row.verdict),
                    batch_number=row.batch_input,
                    drug_name=row.drug_input,
                    manufacturer=row.manufacturer_input,
                    verified_at=row.created_at,
                )
                for row in rows
            ],
            total=total,
            page=page,
            limit=limit,
        )

    async def summary(self, user_id: uuid.UUID) -> ScanSummary:
        """Owner-scoped dashboard counts.

        `no_alert_on_record` is reported under its own name and never folded
        into anything that reads as a clean total (Invariant I2).
        """
        counts = await self.scan_repo.verdict_counts(user_id)
        return ScanSummary(
            total_scans=sum(counts.values()),
            with_published_alert=counts.get(VerificationVerdict.RECALLED.value, 0),
            no_alert_on_record=counts.get(
                VerificationVerdict.NO_ALERT_ON_RECORD.value, 0
            ),
            not_matched=counts.get(VerificationVerdict.NOT_IN_REGISTRY.value, 0),
            # This one IS the user's own count, unlike the global figure Zone 5
            # shows: the dashboard tile is answering "how many of my batches are
            # being watched", which is only meaningful about them.
            monitored_batches=await self.alerts.monitoring.count_for_user(user_id),
        )

    async def delete_scan(self, scan_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Delete one of the user's own scans (P8). Owner-filtered in the query."""
        return await self.scan_repo.delete_by_id(scan_id, user_id)

    @staticmethod
    def _packaging_inputs(
        request: "VerificationRequest | dict[str, Any] | str",
    ) -> tuple[list[str] | None, str | None, str | None, PackagingEvidence | None]:
        """Photo-only inputs for the Zone 4 checks.

        All of these are absent for a manual batch entry, which is exactly what
        makes `packaging` null there — a manual entry has no packaging to look
        at, and an empty panel would imply we looked.

        `packaging_evidence` holds the measurements ml-service took at photo
        time, carried back through the confirm step the same way `raw_text` is.
        Measurements, not conclusions — see `PackagingEvidence` for why.
        """
        if isinstance(request, str):
            return None, None, None, None
        if isinstance(request, dict):
            return (
                request.get("raw_text"),
                request.get("mfg_date"),
                request.get("exp_date"),
                request.get("packaging_evidence"),
            )
        return (
            getattr(request, "raw_text", None),
            getattr(request, "mfg_date", None),
            getattr(request, "exp_date", None),
            getattr(request, "packaging_evidence", None),
        )

    @staticmethod
    def _unpack(
        request: VerificationRequest | dict[str, Any] | str,
    ) -> tuple[Any, Any, Any, float | None]:
        """Accept the schema object, a plain dict, or a bare batch number."""
        if isinstance(request, str):
            return request, None, None, None
        if isinstance(request, dict):
            return (
                request.get("batch_number", ""),
                request.get("drug_name"),
                request.get("manufacturer"),
                request.get("ocr_confidence"),
            )
        return (
            request.batch_number,
            request.drug_name,
            request.manufacturer,
            request.ocr_confidence,
        )

    @staticmethod
    def _to_record(alert: CDSCOAlert, batch_number: str) -> BatchRecordOut:
        """Map a published alert to the frontend's `BatchRecord`.

        Invariant I7: every record carries its provenance. `pdf_url` and
        `page_number` stay null when the source feed genuinely lacks them — a
        fabricated citation is worse than a missing one.
        """
        source = alert.source
        return BatchRecordOut(
            id=alert.id,
            drug_name=alert.drug_name_reported,
            batch_number=batch_number,
            manufacturer=alert.manufacturer_reported,
            nsq_reason=alert.nsq_reason,
            testing_lab=alert.testing_lab,
            alert_published_at=_as_datetime(alert.alert_date) or datetime.now(UTC),
            source=RecordSource(
                pdf_url=source.pdf_url if source else None,
                page_number=alert.source_page,
                checksum=source.file_hash if source else None,
                ingested_at=source.ingested_at if source else None,
            ),
        )

    async def _explain(self, reason: str | None) -> str | None:
        """A plain-language gloss of the finding, if one is available in time.

        Bounded by `EXPLAIN_INLINE_BUDGET_SECONDS`, well below the client
        timeout: a recalled verdict must stay inside the two-second claim, so a
        slow explanation is dropped rather than allowed to delay the answer the
        user actually needs. Cached responses return immediately, and reasons
        repeat heavily across the registry, so most scans hit the cache.

        Invariant I1 is untouched: this decorates a verdict that has already
        been decided by an exact registry lookup. Nothing here can change it.

        `require_known=False` because the reason came from a row we just read —
        re-checking it against the registry would be a second query to confirm
        something we already know.
        """
        if not reason:
            return None
        return await self.explanations.explain(
            reason,
            require_known=False,
            budget_seconds=settings.EXPLAIN_INLINE_BUDGET_SECONDS,
        )

    async def _coverage(self) -> Coverage:
        """Quantify what the search covered — turns "we found nothing" into
        "we completed a search over N records"."""
        return Coverage(
            total_batch_records=await self.batch_repo.count_all(),
            total_alerts_ingested=await self.alert_repo.count_all(),
            last_ingest_date=await self.source_repo.latest_ingested_at(),
            earliest_alert_date=_as_datetime(
                await self.alert_repo.earliest_alert_date()
            ),
            monitored_batch_count=await self.alerts.monitoring.count_all(),
        )

    async def _respond(
        self,
        *,
        verdict: VerificationVerdict,
        batch_number: str,
        drug_name: str | None,
        manufacturer: str | None,
        ocr_confidence: float | None,
        matched_batch_id: Any,
        matched_record: BatchRecordOut | None,
        coverage: Coverage | None,
        registry_updated_at: datetime | None,
        now: datetime,
        start_time: float,
        user_id: uuid.UUID | None = None,
        manufacturer_profile: ManufacturerProfile | None = None,
        drug_profile: DrugProfile | None = None,
        plain_language_reason: str | None = None,
        raw_text: list[str] | None = None,
        mfg_date: str | None = None,
        exp_date: str | None = None,
        evidence: PackagingEvidence | None = None,
    ) -> VerificationResponse:
        """Write the audit row and build the response.

        The log id is the scan id the client gets back, so a result is always
        traceable to the query that produced it.
        """
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Zone 4. Computed AFTER the verdict above and stored alongside it, so
        # revisiting the scan shows the observations that were actually served.
        # Invariant I1 is untouched: these cannot influence a verdict that has
        # already been decided by the registry lookup.
        packaging = await self.packaging.analyse(
            raw_text=raw_text,
            batch_number=batch_number,
            drug_name=drug_name,
            manufacturer=manufacturer,
            mfg_date=mfg_date,
            exp_date=exp_date,
            evidence=evidence,
        )

        log = VerificationLog(
            batch_input=batch_number[:100],
            drug_input=drug_name[:255] if drug_name else None,
            manufacturer_input=manufacturer[:255] if manufacturer else None,
            ocr_confidence=ocr_confidence,
            verdict=verdict.value,
            matched_batch_id=matched_batch_id,
            latency_ms=latency_ms,
            # None for a guest scan, which is deliberate: guest scans are
            # session-scoped and not linked to a person (§3.9).
            user_id=user_id,
            packaging=packaging.model_dump(mode="json") if packaging else None,
        )
        self.session.add(log)
        await self.session.commit()

        # Enrol the batch in the backward channel. Round2 §Zone 5: for a
        # signed-in user this is automatic, and the card says so. A guest is not
        # enrolled — there would be nobody to notify, and a guest scan is
        # deliberately not linked to a person (§3.9).
        if user_id is not None:
            await self.alerts.enrol_from_scan(
                user_id=user_id,
                scan_id=log.id,
                batch_number=batch_number,
                drug_name=drug_name,
                manufacturer=manufacturer,
            )
            await self.session.commit()

        monitoring = await self.alerts.monitoring_state(user_id, batch_number)

        return VerificationResponse(
            id=log.id,
            verdict=verdict,
            batch_number=batch_number,
            drug_name=drug_name,
            manufacturer=manufacturer,
            verified_at=now,
            latency_ms=latency_ms,
            registry_updated_at=registry_updated_at,
            matched_record=matched_record,
            plain_language_reason=plain_language_reason,
            coverage=coverage,
            packaging=packaging,
            manufacturer_profile=manufacturer_profile,
            drug_profile=drug_profile,
            monitoring=monitoring,
        )
