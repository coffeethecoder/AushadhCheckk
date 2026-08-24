"""Service for deterministic, idempotent CDSCO dataset ingestion."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import (
    parse_date_flexible,
)
from app.models.review import ExtractionMethod, FailureReason
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.inventory_repo import InventoryRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.review import ReviewDraft
from app.services.alert_service import AlertService
from app.services.review_service import ReviewService


def _clip(value: Any, limit: int) -> str | None:
    """Trim an untrusted field to the column width, or None when empty."""
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] if text else None


@dataclass
class IngestionStats:
    """Metrics tracking ingestion operations and entity creation."""

    document_name: str = ""
    authority: str = "CDSCO"
    records_total: int = 0
    records_processed: int = 0
    medicines_created: int = 0
    medicines_existing: int = 0
    manufacturers_created: int = 0
    manufacturers_existing: int = 0
    batches_created: int = 0
    batches_existing: int = 0
    sources_created: int = 0
    sources_existing: int = 0
    alerts_created: int = 0
    alerts_existing: int = 0
    # Backward-channel notifications written by the post-ingest sweep.
    alerts_delivered: int = 0
    # Rows held for human review rather than dropped (Invariant I3).
    queued_for_review: int = 0
    # Stocked items newly flagged by this ingest.
    inventory_flagged: int = 0
    date_anomalies: int = 0
    missing_mfg_dates: int = 0
    missing_exp_dates: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0

    @property
    def source_created(self) -> bool:
        """Backward-compatible property for source creation check."""
        return self.sources_created > 0


class CDSCOIngestionService:
    """Orchestrates deterministic, idempotent ingestion of CDSCO records into PostgreSQL."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.medicine_repo = MedicineRepository(session)
        self.manufacturer_repo = ManufacturerRepository(session)
        self.batch_repo = BatchRepository(session)
        self.source_repo = SourceRepository(session)
        self.alert_repo = AlertRepository(session)

    async def _enqueue_for_review(
        self,
        raw: dict[str, Any],
        *,
        source: Any,
        failure_reason: FailureReason,
        stats: "IngestionStats",
        extraction: ExtractionMethod = ExtractionMethod.DETERMINISTIC,
        confidence: float | None = None,
    ) -> None:
        """Hold an unvalidatable row for a person instead of discarding it.

        This is Invariant I3 in the ingest path. Counting a failure in
        `stats.errors` and moving on means a published recall silently never
        reaches the registry, and nobody finds out — the row is not wrong, it is
        merely unreadable by the parser, and a human can usually fix it in
        seconds.

        Failing to queue must never fail the ingest: the rows that DID parse are
        more valuable than the one that did not.
        """
        try:
            await ReviewService(self.session).enqueue(
                ingest_run=stats.document_name or "unknown",
                source_document=stats.document_name or "unknown",
                source_id=getattr(source, "id", None),
                failure_reason=failure_reason,
                extraction=extraction,
                confidence=confidence,
                draft=ReviewDraft(
                    drug_name=_clip(raw.get("drug_name"), 255),
                    batch_no=_clip(raw.get("batch_no") or raw.get("batch_number"), 100),
                    manufacturer=_clip(raw.get("manufacturer"), 255),
                    alert_type=_clip(raw.get("nsq_reason") or raw.get("nsq_result"), 255),
                    authority=_clip(raw.get("tested_by") or raw.get("reported_by"), 255),
                    month=_clip(raw.get("alert_date") or raw.get("source_month"), 50),
                ),
                # The row as published, so a reviewer checks our reading against
                # the document rather than against our own summary.
                raw_lines=[f"{k}: {v}" for k, v in raw.items() if v not in (None, "")],
                source_page=raw.get("source_page"),
            )
            stats.queued_for_review += 1
        except Exception as exc:
            stats.errors.append(f"Could not queue row for review: {type(exc).__name__}")

    @staticmethod
    def calculate_file_hash(file_path: Path | str) -> str:
        """Compute SHA-256 hash of a file for deterministic provenance tracking."""
        hasher = hashlib.sha256()
        with Path(file_path).open("rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    @staticmethod
    def extract_records_from_data(
        data: dict[str, Any], file_name: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Normalize dataset format into metadata dict and a list of uniform record dicts.

        Supports:
        1. Record-list format: {"metadata": {...}, "records": [{...}, ...]}
        2. Aligned-list format: {"drug_name": [...], "batch_number": [...], ...}
        """
        if "records" in data and isinstance(data["records"], list):
            metadata = data.get("metadata", {})
            return metadata, data["records"]

        if "drug_name" in data and isinstance(data["drug_name"], list):
            drug_list = data["drug_name"]
            n = len(drug_list)

            batch_list = data.get("batch_number", [])
            mfg_list = data.get("manufacturer", [])
            nsq_list = data.get("nsq_result", [])
            mfg_date_list = data.get("mfg_date", [None] * n)
            exp_date_list = data.get("exp_date", [None] * n)
            rep_lab_list = data.get("reporting_lab", [None] * n)
            reported_by_list = data.get("reported_by", [None] * n)
            source_month_list = data.get("source_month", [None] * n)

            # Check list lengths
            if not (len(batch_list) == n and len(mfg_list) == n and len(nsq_list) == n):
                raise ValueError(
                    f"Aligned list lengths do not match: drug_name={n}, batch_number={len(batch_list)}, manufacturer={len(mfg_list)}, nsq_result={len(nsq_list)}"
                )

            records: list[dict[str, Any]] = []
            for i in range(n):
                records.append(
                    {
                        "s_no": i + 1,
                        "drug_name": drug_list[i],
                        "batch_no": batch_list[i],
                        "manufacturer": mfg_list[i],
                        "mfg_date": mfg_date_list[i] if i < len(mfg_date_list) else None,
                        "exp_date": exp_date_list[i] if i < len(exp_date_list) else None,
                        "nsq_reason": nsq_list[i],
                        "tested_by": reported_by_list[i] if i < len(reported_by_list) else None,
                        "source_reference": rep_lab_list[i] if i < len(rep_lab_list) else None,
                        "source_month": (
                            source_month_list[i] if i < len(source_month_list) else None
                        ),
                        "alert_date": source_month_list[i] if i < len(source_month_list) else None,
                    }
                )

            metadata = {
                "authority": "CDSCO",
                "document_name": f"CDSCO NSQ Drug Alerts Registry ({file_name})",
                "filename": file_name,
                "month_year": "2019-2026",
            }
            return metadata, records

        raise ValueError("Unsupported dataset structure. Expected 'records' list or aligned lists.")

    async def ingest_records(
        self,
        records: list[dict[str, Any]],
        metadata: dict[str, Any] | None = None,
        file_hash: str | None = None,
        dry_run: bool = False,
    ) -> IngestionStats:
        """Ingest a list of CDSCO records (from files, scraper, or API) with full idempotency."""
        if metadata is None:
            metadata = {}

        doc_name = metadata.get("document_name", "CDSCO Live Scraper Feed")
        authority = metadata.get("authority", "CDSCO")

        stats = IngestionStats(
            document_name=doc_name,
            authority=authority,
            records_total=len(records),
        )

        # 1. Ingest / Retrieve Source Record
        source, src_created = await self.source_repo.get_or_create(
            authority=stats.authority,
            document_name=stats.document_name,
            pdf_url=metadata.get("pdf_url"),
            filename=metadata.get("filename", "cdsco_scraper"),
            file_hash=file_hash or metadata.get("file_hash"),
            month_year=metadata.get("month_year", "2026"),
            status="completed",
        )
        if src_created:
            stats.sources_created += 1
        else:
            stats.sources_existing += 1

        # In-memory session caches for high-throughput batch resolution
        medicine_cache: dict[str, tuple[Any, bool]] = {}
        manufacturer_cache: dict[str, tuple[Any, bool]] = {}
        batch_cache: dict[tuple[str, Any, Any], tuple[Any, bool]] = {}
        alert_cache: dict[tuple[Any, Any, Any], tuple[Any, bool]] = {}

        # 2. Process Records Sequentially
        for raw in records:
            stats.records_processed += 1

            # Validation: Check mandatory fields (supporting both batch_no and batch_number, nsq_reason and nsq_result)
            drug_raw = raw.get("drug_name")
            batch_raw = raw.get("batch_no") or raw.get("batch_number")
            mfg_raw = raw.get("manufacturer")
            nsq_raw = raw.get("nsq_reason") or raw.get("nsq_result")
            alert_date_raw = raw.get("alert_date") or raw.get("source_month")
            testing_lab_raw = raw.get("tested_by") or raw.get("reported_by")
            source_ref_raw = raw.get("source_reference") or raw.get("reporting_lab")

            if not all([drug_raw, batch_raw, mfg_raw, nsq_raw]):
                # Invariant I3: a row we cannot validate does NOT get dropped.
                # An unparsed alert is a missed recall, so it goes to a human.
                await self._enqueue_for_review(
                    raw,
                    source=source,
                    failure_reason=FailureReason.MISSING_FIELD,
                    stats=stats,
                )
                stats.skipped += 1
                stats.errors.append(
                    f"Row S.No {raw.get('s_no', stats.records_processed)}: missing mandatory text fields (drug, batch, manufacturer, or reason)"
                )
                continue

            # Validate alert_date
            alert_date = None
            if alert_date_raw:
                alert_date = parse_date_flexible(str(alert_date_raw))
                if not alert_date:
                    await self._enqueue_for_review(
                        raw,
                        source=source,
                        failure_reason=FailureReason.AMBIGUOUS_BATCH,
                        stats=stats,
                    )
                    stats.skipped += 1
                    stats.errors.append(
                        f"Row S.No {raw.get('s_no', stats.records_processed)}: invalid alert_date format: {alert_date_raw}"
                    )
                    continue
            else:
                alert_date = parse_date_flexible("2026-01-01")

            mfg_raw_val = raw.get("mfg_date")
            exp_raw_val = raw.get("exp_date")

            if not mfg_raw_val or not str(mfg_raw_val).strip():
                stats.missing_mfg_dates += 1
                mfg_date = None
            else:
                mfg_date = parse_date_flexible(str(mfg_raw_val))

            if not exp_raw_val or not str(exp_raw_val).strip():
                stats.missing_exp_dates += 1
                exp_date = None
            else:
                exp_date = parse_date_flexible(str(exp_raw_val))

            # Handle anomalous dates (expiry before mfg)
            if mfg_date and exp_date and exp_date < mfg_date:
                stats.date_anomalies += 1
                # Preserve the alert and batch, but nullify contradictory expiry date to maintain integrity
                exp_date = None

            # Step 2A: Medicine (get or create with cache)
            drug_str = str(drug_raw)
            if drug_str in medicine_cache:
                medicine, _ = medicine_cache[drug_str]
                stats.medicines_existing += 1
            else:
                medicine, med_created = await self.medicine_repo.get_or_create(
                    brand_name=drug_str,
                    composition=raw.get("label_claim"),
                )
                medicine_cache[drug_str] = (medicine, med_created)
                if med_created:
                    stats.medicines_created += 1
                else:
                    stats.medicines_existing += 1

            # Step 2B: Manufacturer (get or create with cache)
            mfg_str = str(mfg_raw)
            if mfg_str in manufacturer_cache:
                mfg, _ = manufacturer_cache[mfg_str]
                stats.manufacturers_existing += 1
            else:
                mfg, mfg_created = await self.manufacturer_repo.get_or_create(
                    name=mfg_str,
                    address=raw.get("manufacturer_address"),
                )
                manufacturer_cache[mfg_str] = (mfg, mfg_created)
                if mfg_created:
                    stats.manufacturers_created += 1
                else:
                    stats.manufacturers_existing += 1

            # Step 2C: Batch (get or create with cache)
            batch_key = (str(batch_raw), medicine.id, mfg.id)
            if batch_key in batch_cache:
                batch, _ = batch_cache[batch_key]
                stats.batches_existing += 1
            else:
                batch, batch_created = await self.batch_repo.get_or_create(
                    batch_number=str(batch_raw),
                    medicine_id=medicine.id,
                    manufacturer_id=mfg.id,
                    manufacturing_date=mfg_date,
                    expiry_date=exp_date,
                )
                batch_cache[batch_key] = (batch, batch_created)
                if batch_created:
                    stats.batches_created += 1
                else:
                    stats.batches_existing += 1

            # Step 2D: CDSCO Alert (get or create with cache)
            alert_key = (batch.id, source.id, alert_date)
            if alert_key in alert_cache:
                _alert, _ = alert_cache[alert_key]
                stats.alerts_existing += 1
            else:
                _alert, alert_created = await self.alert_repo.get_or_create(
                    batch_id=batch.id,
                    source_id=source.id,
                    drug_name_reported=drug_str,
                    manufacturer_reported=mfg_str,
                    nsq_reason=str(nsq_raw),
                    alert_date=alert_date,
                    testing_lab=testing_lab_raw,
                    source_page=raw.get("source_page"),
                    source_reference=source_ref_raw,
                )
                alert_cache[alert_key] = (_alert, alert_created)
                if alert_created:
                    stats.alerts_created += 1
                else:
                    stats.alerts_existing += 1

        if dry_run:
            await self.session.rollback()
        else:
            await self.session.commit()
            # The backward channel. Newly ingested alerts are matched against
            # every monitored batch and notifications are written for affected
            # users. This runs on every ingest, is idempotent, and is the reason
            # a patient who scanned two months ago hears about a recall at all.
            #
            # After the commit, deliberately: a fan-out failure must not roll
            # back a successful registry ingest. An un-notified user is
            # recoverable by re-running the sweep; a lost alert row is not.
            stats.alerts_delivered = await AlertService(self.session).sweep()
            # The pharmacist half: stock already on a shelf is re-checked too, so
            # a chemist does not have to think to ask.
            stats.inventory_flagged = await InventoryRepository(self.session).flag_newly_alerted()
            await self.session.commit()

        return stats

    async def ingest_file(self, file_path: Path | str, dry_run: bool = False) -> IngestionStats:
        """Ingest a JSON dataset file idempotently with full transaction safety."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset file not found: {path}")

        file_hash = self.calculate_file_hash(path)
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        metadata, records = self.extract_records_from_data(data, path.name)
        return await self.ingest_records(
            records=records,
            metadata=metadata,
            file_hash=file_hash,
            dry_run=dry_run,
        )
