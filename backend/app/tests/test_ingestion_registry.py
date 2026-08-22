"""Tests for Phase 2B CDSCO registry ingestion, normalization, and idempotency."""

import json
import tempfile
import uuid
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.normalization import (
    normalize_batch_number,
    normalize_manufacturer_name,
)
from app.models import Batch, CDSCOAlert, Manufacturer, Medicine
from app.repositories import (
    AlertRepository,
    BatchRepository,
    ManufacturerRepository,
    MedicineRepository,
    SourceRepository,
)
from app.services.ingestion_service import CDSCOIngestionService


@pytest.mark.asyncio
async def test_1_seed_dataset_loads_successfully(db_session: AsyncSession):
    """Test 1: Seed dataset loads successfully and creates/validates expected entities."""
    seed_file = (
        Path(__file__).resolve().parent.parent.parent / "data" / "cdsco" / "sample_nsq_records.json"
    )
    service = CDSCOIngestionService(db_session)
    stats = await service.ingest_file(seed_file)

    assert stats.records_processed == 12
    assert (stats.alerts_created + stats.alerts_existing) == 12
    assert (stats.batches_created + stats.batches_existing) == 12
    assert stats.skipped == 0
    assert len(stats.errors) == 0


@pytest.mark.asyncio
async def test_2_medicine_relationships(db_session: AsyncSession):
    """Test 2: Medicine relationships are correctly mapped to batches."""
    med_repo = MedicineRepository(db_session)
    batch_repo = BatchRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)

    med, _ = await med_repo.get_or_create("Paracetamol Tablets IP 500mg")
    mfg, _ = await mfg_repo.get_or_create("Cipla Ltd.")

    batch_num = f"TEST-REL-{uuid.uuid4().hex[:6].upper()}"
    _batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    await db_session.commit()

    stmt = select(Medicine).options(selectinload(Medicine.batches)).where(Medicine.id == med.id)
    res = await db_session.execute(stmt)
    loaded_med = res.scalar_one()

    assert any(b.batch_number == batch_num for b in loaded_med.batches)


@pytest.mark.asyncio
async def test_3_manufacturer_relationships(db_session: AsyncSession):
    """Test 3: Manufacturer relationships are correctly mapped to batches."""
    med_repo = MedicineRepository(db_session)
    batch_repo = BatchRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)

    med, _ = await med_repo.get_or_create("Amoxicillin 500mg")
    mfg, _ = await mfg_repo.get_or_create("Sun Pharma Laboratories Ltd.")

    batch_num = f"SUN-REL-{uuid.uuid4().hex[:6].upper()}"
    _batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    await db_session.commit()

    stmt = (
        select(Manufacturer)
        .options(selectinload(Manufacturer.batches))
        .where(Manufacturer.id == mfg.id)
    )
    res = await db_session.execute(stmt)
    loaded_mfg = res.scalar_one()

    assert any(b.batch_number == batch_num for b in loaded_mfg.batches)


@pytest.mark.asyncio
async def test_4_batch_points_to_correct_medicine_and_manufacturer(db_session: AsyncSession):
    """Test 4: Batch points to the correct foreign key entities."""
    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)

    med, _ = await med_repo.get_or_create("Telmisartan Tablets IP 40mg")
    mfg, _ = await mfg_repo.get_or_create("Glenmark Pharmaceuticals Ltd.")

    batch_num = f"TEL-CHK-{uuid.uuid4().hex[:6].upper()}"
    batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
        manufacturing_date=date(2025, 1, 1),
        expiry_date=date(2027, 1, 1),
    )
    await db_session.commit()

    stmt = (
        select(Batch)
        .options(selectinload(Batch.medicine), selectinload(Batch.manufacturer))
        .where(Batch.id == batch.id)
    )
    res = await db_session.execute(stmt)
    loaded_batch = res.scalar_one()

    assert loaded_batch.medicine.id == med.id
    assert loaded_batch.manufacturer.id == mfg.id
    assert loaded_batch.medicine.brand_name == "TELMISARTAN TABLETS IP 40MG"


@pytest.mark.asyncio
async def test_5_cdsco_alert_points_to_batch_and_source(db_session: AsyncSession):
    """Test 5: CDSCO alert points to correct batch and source."""
    src_repo = SourceRepository(db_session)
    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)
    alert_repo = AlertRepository(db_session)

    source, _ = await src_repo.get_or_create(
        authority="CDSCO",
        document_name="Test_Alert_Doc.pdf",
        file_hash=f"hash-{uuid.uuid4().hex}",
    )
    med, _ = await med_repo.get_or_create("Pantoprazole 40mg")
    mfg, _ = await mfg_repo.get_or_create("Cipla Ltd.")
    batch, _ = await batch_repo.get_or_create(
        batch_number=f"PT-{uuid.uuid4().hex[:4].upper()}",
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )

    alert, created = await alert_repo.get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported="Pantoprazole Gastro-resistant Tablets IP 40mg",
        manufacturer_reported="Cipla Ltd.",
        nsq_reason="Fails dissolution test",
        alert_date=date(2026, 1, 31),
    )
    await db_session.commit()

    assert created is True
    stmt = (
        select(CDSCOAlert)
        .options(selectinload(CDSCOAlert.batch), selectinload(CDSCOAlert.source))
        .where(CDSCOAlert.id == alert.id)
    )
    res = await db_session.execute(stmt)
    loaded_alert = res.scalar_one()

    assert loaded_alert.batch.id == batch.id
    assert loaded_alert.source.id == source.id


@pytest.mark.asyncio
async def test_6_running_seed_twice_does_not_duplicate(db_session: AsyncSession):
    """Test 6: Idempotent ingestion - second run creates 0 duplicates."""
    service = CDSCOIngestionService(db_session)
    uniq = uuid.uuid4().hex[:6].upper()

    temp_payload = {
        "metadata": {
            "document_name": f"Idempotency_Test_Doc_{uniq}.pdf",
            "authority": "CDSCO",
        },
        "records": [
            {
                "s_no": 1,
                "drug_name": f"Idempotent Test Drug {uniq}",
                "batch_no": f"IDEM-{uniq}",
                "manufacturer": f"Idempotent Pharma {uniq} Ltd.",
                "nsq_reason": "Failed dissolution test",
                "alert_date": "2026-01-31",
            }
        ],
    }

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
        json.dump(temp_payload, tf)
        temp_path = tf.name

    try:
        # First run on fresh batch
        stats1 = await service.ingest_file(temp_path)
        assert stats1.records_processed == 1
        assert stats1.alerts_created == 1
        assert stats1.batches_created == 1
        assert stats1.source_created is True

        # Second run on same dataset
        stats2 = await service.ingest_file(temp_path)
        assert stats2.records_processed == 1
        assert stats2.alerts_created == 0
        assert stats2.alerts_existing == 1
        assert stats2.batches_created == 0
        assert stats2.batches_existing == 1
        assert stats2.source_created is False
    finally:
        Path(temp_path).unlink()


def test_7_batch_normalization():
    """Test 7: Batch normalization strips whitespace, uppercases, and removes internal spaces."""
    assert normalize_batch_number(" ab 1234 ") == "AB1234"
    assert normalize_batch_number("  pct - 2401 ") == "PCT-2401"
    assert normalize_batch_number("cef / 102") == "CEF/102"
    assert normalize_batch_number("t-24019") == "T-24019"


def test_8_manufacturer_normalization():
    """Test 8: Manufacturer normalization handles deterministic variations."""
    assert (
        normalize_manufacturer_name("M/s Sun Pharma Laboratories Ltd.")
        == "SUN PHARMA LABORATORIES LTD."
    )
    assert normalize_manufacturer_name("M/S Abbott India Ltd") == "ABBOTT INDIA LTD"
    assert normalize_manufacturer_name("  Cipla   Ltd.  ") == "CIPLA LTD."


@pytest.mark.asyncio
async def test_9_duplicate_source_file_hash_detected(db_session: AsyncSession):
    """Test 9: Source repository retrieves existing source when matching file_hash is provided."""
    src_repo = SourceRepository(db_session)
    test_hash = f"sha256-test-{uuid.uuid4().hex}"
    doc_name = f"Monthly_Alert_1_{test_hash}.pdf"

    src1, created1 = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=doc_name,
        file_hash=test_hash,
    )
    await db_session.commit()
    assert created1 is True

    src2, created2 = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=doc_name,
        file_hash=test_hash,
    )
    assert created2 is False
    assert src1.id == src2.id


@pytest.mark.asyncio
async def test_10_invalid_required_fields_rejected(db_session: AsyncSession):
    """Test 10: Ingestion pipeline rejects records missing mandatory fields or invalid dates."""
    service = CDSCOIngestionService(db_session)
    uniq = uuid.uuid4().hex[:6].upper()

    invalid_payload = {
        "metadata": {
            "document_name": f"Invalid_Test_Document_{uniq}.pdf",
            "authority": "CDSCO",
        },
        "records": [
            {
                "s_no": 1,
                "drug_name": "",  # missing drug name
                "batch_no": f"BATCH-1-{uniq}",
                "manufacturer": f"Pharma Co {uniq}",
                "nsq_reason": "Failed dissolution",
                "alert_date": "2026-01-31",
            },
            {
                "s_no": 2,
                "drug_name": f"Valid Drug 500mg {uniq}",
                "batch_no": f"BATCH-2-{uniq}",
                "manufacturer": f"Pharma Co {uniq}",
                "nsq_reason": "Failed assay",
                "alert_date": "invalid-date-string",  # invalid date
            },
            {
                "s_no": 3,
                "drug_name": f"Valid Drug 500mg {uniq}",
                "batch_no": f"BATCH-3-{uniq}",
                "manufacturer": f"Pharma Co {uniq}",
                "nsq_reason": "Failed assay",
                "mfg_date": "01/2026",
                "exp_date": "01/2024",  # expiry precedes mfg
                "alert_date": "2026-01-31",
            },
        ],
    }

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
        json.dump(invalid_payload, tf)
        temp_path = tf.name

    stats = await service.ingest_file(temp_path)
    Path(temp_path).unlink()

    assert stats.records_processed == 3
    assert stats.skipped == 2
    assert stats.date_anomalies == 1
    assert stats.alerts_created == 1
    assert len(stats.errors) == 2
