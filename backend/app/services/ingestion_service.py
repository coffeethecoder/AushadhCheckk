"""Service for deterministic, idempotent CDSCO dataset ingestion."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import (
    parse_date_flexible,
)
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository


@dataclass
class IngestionStats:
    """Metrics tracking ingestion operations and entity creation."""

    document_name: str = ""
    authority: str = "CDSCO"
    records_processed: int = 0
    medicines_created: int = 0
    medicines_existing: int = 0
    manufacturers_created: int = 0
    manufacturers_existing: int = 0
    batches_created: int = 0
    batches_existing: int = 0
    alerts_created: int = 0
    alerts_existing: int = 0
    source_created: bool = False
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0


class CDSCOIngestionService:
    """Orchestrates deterministic, idempotent ingestion of CDSCO records into PostgreSQL."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.medicine_repo = MedicineRepository(session)
        self.manufacturer_repo = ManufacturerRepository(session)
        self.batch_repo = BatchRepository(session)
        self.source_repo = SourceRepository(session)
        self.alert_repo = AlertRepository(session)

    @staticmethod
    def calculate_file_hash(file_path: Path | str) -> str:
        """Compute SHA-256 hash of a file for deterministic provenance tracking."""
        hasher = hashlib.sha256()
        with Path(file_path).open("rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    async def ingest_file(self, file_path: Path | str) -> IngestionStats:
        """Ingest a JSON dataset file idempotently with full transaction safety."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Seed dataset file not found: {path}")

        file_hash = self.calculate_file_hash(path)
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        metadata = data.get("metadata", {})
        records = data.get("records", [])

        stats = IngestionStats(
            document_name=metadata.get("document_name", path.name),
            authority=metadata.get("authority", "CDSCO"),
        )

        # 1. Ingest / Retrieve Source Record
        source, src_created = await self.source_repo.get_or_create(
            authority=stats.authority,
            document_name=stats.document_name,
            pdf_url=metadata.get("pdf_url"),
            filename=metadata.get("filename", path.name),
            file_hash=file_hash,
            month_year=metadata.get("month_year"),
            status="completed",
        )
        stats.source_created = src_created

        # 2. Process Records Sequentially
        for raw in records:
            stats.records_processed += 1

            # Validation: Check mandatory fields
            drug_raw = raw.get("drug_name")
            batch_raw = raw.get("batch_no")
            mfg_raw = raw.get("manufacturer")
            nsq_raw = raw.get("nsq_reason")
            alert_date_raw = raw.get("alert_date")

            if not all([drug_raw, batch_raw, mfg_raw, nsq_raw, alert_date_raw]):
                stats.skipped += 1
                stats.errors.append(
                    f"Row S.No {raw.get('s_no', 'unknown')}: missing mandatory fields (drug, batch, manufacturer, reason, alert_date)"
                )
                continue

            # Validate date formats
            alert_date = parse_date_flexible(alert_date_raw)
            if not alert_date:
                stats.skipped += 1
                stats.errors.append(
                    f"Row S.No {raw.get('s_no')}: invalid alert_date format: {alert_date_raw}"
                )
                continue

            mfg_date = parse_date_flexible(raw.get("mfg_date"))
            exp_date = parse_date_flexible(raw.get("exp_date"))

            if mfg_date and exp_date and exp_date < mfg_date:
                stats.skipped += 1
                stats.errors.append(
                    f"Row S.No {raw.get('s_no')}: expiry_date ({exp_date}) precedes mfg_date ({mfg_date})"
                )
                continue

            # Step 2A: Medicine (get or create)
            medicine, med_created = await self.medicine_repo.get_or_create(
                brand_name=drug_raw,
                composition=raw.get("label_claim"),
            )
            if med_created:
                stats.medicines_created += 1
            else:
                stats.medicines_existing += 1

            # Step 2B: Manufacturer (get or create)
            mfg, mfg_created = await self.manufacturer_repo.get_or_create(
                name=mfg_raw,
                address=raw.get("manufacturer_address"),
            )
            if mfg_created:
                stats.manufacturers_created += 1
            else:
                stats.manufacturers_existing += 1

            # Step 2C: Batch (get or create)
            batch, batch_created = await self.batch_repo.get_or_create(
                batch_number=batch_raw,
                medicine_id=medicine.id,
                manufacturer_id=mfg.id,
                manufacturing_date=mfg_date,
                expiry_date=exp_date,
            )
            if batch_created:
                stats.batches_created += 1
            else:
                stats.batches_existing += 1

            # Step 2D: CDSCO Alert (get or create)
            _alert, alert_created = await self.alert_repo.get_or_create(
                batch_id=batch.id,
                source_id=source.id,
                drug_name_reported=drug_raw,
                manufacturer_reported=mfg_raw,
                nsq_reason=nsq_raw,
                alert_date=alert_date,
                testing_lab=raw.get("tested_by"),
                source_page=raw.get("source_page"),
                source_reference=raw.get("source_reference"),
            )
            if alert_created:
                stats.alerts_created += 1
            else:
                stats.alerts_existing += 1

        # Commit entire transaction
        await self.session.commit()
        return stats
