"""Deterministic CDSCO batch verification service."""

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import (
    normalize_batch_number,
    normalize_drug_name,
    normalize_manufacturer_name,
)
from app.models.verification_log import VerificationLog
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.schemas.verification import (
    AlertDetail,
    BatchDetail,
    SourceDetail,
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
)


class VerificationService:
    """Service executing deterministic exact lookups against the CDSCO batch registry."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.batch_repo = BatchRepository(session)
        self.alert_repo = AlertRepository(session)

    async def verify(
        self,
        request: VerificationRequest | dict[str, Any] | str,
    ) -> VerificationResponse:
        """Verify a medicine batch deterministically against official CDSCO records.

        Verdicts:
        - RECALLED: Batch exists and has active CDSCO NSQ recall alert(s).
        - NO_RECALL_FOUND: Batch exists in registry with no published alerts on record.
        - UNVERIFIED: Batch is not present in the CDSCO registry.
        - INVALID_INPUT: Batch number is empty, missing, or malformed.
        """
        start_time = time.perf_counter()
        now = datetime.now(UTC)

        # Parse request inputs
        if isinstance(request, str):
            raw_batch = request
            raw_drug = None
            raw_mfg = None
            ocr_conf = None
        elif isinstance(request, dict):
            raw_batch = request.get("batch_number", "")
            raw_drug = request.get("drug_name")
            raw_mfg = request.get("manufacturer")
            ocr_conf = request.get("ocr_confidence")
        else:
            raw_batch = request.batch_number
            raw_drug = request.drug_name
            raw_mfg = request.manufacturer
            ocr_conf = request.ocr_confidence

        # 1. Input Normalization
        norm_batch = normalize_batch_number(str(raw_batch) if raw_batch else "")
        norm_drug = normalize_drug_name(str(raw_drug)) if raw_drug else None
        norm_mfg = normalize_manufacturer_name(str(raw_mfg)) if raw_mfg else None

        # 2. Check for INVALID_INPUT
        if not norm_batch:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            log = VerificationLog(
                batch_input=str(raw_batch) if raw_batch is not None else "",
                drug_input=norm_drug,
                manufacturer_input=norm_mfg,
                ocr_confidence=ocr_conf,
                verdict=VerificationVerdict.INVALID_INPUT.value,
                matched_batch_id=None,
            )
            self.session.add(log)
            await self.session.commit()

            return VerificationResponse(
                verdict=VerificationVerdict.INVALID_INPUT,
                batch_number=str(raw_batch) if raw_batch is not None else "",
                drug_name=norm_drug,
                manufacturer=norm_mfg,
                batch=None,
                alerts=[],
                disclaimer="Invalid or empty batch number provided for verification.",
                verified_at=now,
                latency_ms=latency_ms,
                log_id=log.id,
            )

        # 3. Deterministic Exact Batch Lookup (BatchRepository)
        matched_batches = await self.batch_repo.find_by_batch_number(norm_batch)

        if not matched_batches:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            log = VerificationLog(
                batch_input=norm_batch,
                drug_input=norm_drug,
                manufacturer_input=norm_mfg,
                ocr_confidence=ocr_conf,
                verdict=VerificationVerdict.UNVERIFIED.value,
                matched_batch_id=None,
            )
            self.session.add(log)
            await self.session.commit()

            return VerificationResponse(
                verdict=VerificationVerdict.UNVERIFIED,
                batch_number=norm_batch,
                drug_name=norm_drug,
                manufacturer=norm_mfg,
                batch=None,
                alerts=[],
                disclaimer="Batch not found in CDSCO regulatory database. This does not certify that the product is genuine or safe.",
                verified_at=now,
                latency_ms=latency_ms,
                log_id=log.id,
            )

        # 4. Resolve Best Matching Batch and Associated CDSCO Alerts
        primary_batch = matched_batches[0]
        if len(matched_batches) > 1:
            for b in matched_batches:
                if norm_drug and b.medicine and norm_drug in b.medicine.brand_name.upper():
                    primary_batch = b
                    break
                if norm_mfg and b.manufacturer and norm_mfg in b.manufacturer.name.upper():
                    primary_batch = b
                    break

        # Collect all alerts for the batch(es)
        alerts = await self.alert_repo.find_alerts_for_batch(primary_batch.id)

        # Construct BatchDetail schema
        batch_detail = BatchDetail(
            id=primary_batch.id,
            batch_number=primary_batch.batch_number,
            brand_name=primary_batch.medicine.brand_name if primary_batch.medicine else "",
            generic_name=primary_batch.medicine.generic_name if primary_batch.medicine else None,
            composition=primary_batch.medicine.composition if primary_batch.medicine else None,
            manufacturer_name=primary_batch.manufacturer.name if primary_batch.manufacturer else "",
            manufacturing_date=primary_batch.manufacturing_date,
            expiry_date=primary_batch.expiry_date,
        )

        # 5. Build Verdict
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

        if alerts:
            verdict = VerificationVerdict.RECALLED
            disclaimer = (
                "WARNING: CDSCO has issued a Not-of-Standard-Quality (NSQ) recall alert for this batch. "
                "Do not dispense or consume."
            )
            alert_details = [
                AlertDetail(
                    id=a.id,
                    drug_name_reported=a.drug_name_reported,
                    manufacturer_reported=a.manufacturer_reported,
                    nsq_reason=a.nsq_reason,
                    testing_lab=a.testing_lab,
                    alert_date=a.alert_date,
                    source_page=a.source_page,
                    source_reference=a.source_reference,
                    source=SourceDetail(
                        id=a.source.id,
                        authority=a.source.authority,
                        document_name=a.source.document_name,
                        pdf_url=a.source.pdf_url,
                        filename=a.source.filename,
                        file_hash=a.source.file_hash,
                        month_year=a.source.month_year,
                    )
                    if a.source
                    else None,
                )
                for a in alerts
            ]
        else:
            verdict = VerificationVerdict.NO_RECALL_FOUND
            disclaimer = (
                "No CDSCO recall alert on record for this batch. "
                "IMPORTANT: No alert on record does not guarantee that the product is genuine or safe."
            )
            alert_details = []

        # 6. Audit Logging into verification_logs
        log = VerificationLog(
            batch_input=norm_batch,
            drug_input=norm_drug or batch_detail.brand_name,
            manufacturer_input=norm_mfg or batch_detail.manufacturer_name,
            ocr_confidence=ocr_conf,
            verdict=verdict.value,
            matched_batch_id=primary_batch.id,
        )
        self.session.add(log)
        await self.session.commit()

        return VerificationResponse(
            verdict=verdict,
            batch_number=norm_batch,
            drug_name=batch_detail.brand_name,
            manufacturer=batch_detail.manufacturer_name,
            batch=batch_detail,
            alerts=alert_details,
            disclaimer=disclaimer,
            verified_at=now,
            latency_ms=latency_ms,
            log_id=log.id,
        )
