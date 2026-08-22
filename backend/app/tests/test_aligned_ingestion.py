"""Tests for aligned-list CDSCO dataset ingestion, dry-run simulation, and idempotency."""

import json
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.services.ingestion_service import CDSCOIngestionService


def create_temp_aligned_json(payload: dict) -> str:
    """Helper to write temporary json dataset."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
        json.dump(payload, tf)
        return tf.name


@pytest.mark.asyncio
async def test_1_aligned_lists_convert_into_records(db_session: AsyncSession):
    """Test 1: Aligned lists convert into records correctly."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Test Drug A {uniq}", f"Test Drug B {uniq}"],
        "batch_number": [f"B-{uniq}-1", f"B-{uniq}-2"],
        "manufacturer": [f"M/s Test Mfg {uniq} Ltd", f"Test Mfg 2 {uniq} Ltd"],
        "mfg_date": ["2025-01-01", "2025-02-01"],
        "exp_date": ["2027-01-01", "2027-02-01"],
        "nsq_result": ["Fails dissolution", "Fails assay"],
        "reporting_lab": ["CDSCO lab", "State lab"],
        "reported_by": ["CDL Kolkata", "RDTL Guwahati"],
        "source_month": ["Jan-2025", "Feb-2025"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.records_total == 2
        assert stats.records_processed == 2
        assert stats.medicines_created == 2
        assert stats.manufacturers_created == 2
        assert stats.batches_created == 2
        assert stats.alerts_created == 2
        assert stats.skipped == 0
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_2_unequal_lists_are_rejected(db_session: AsyncSession):
    """Test 2: Unequal list lengths raise ValueError."""
    payload = {
        "drug_name": ["Drug A", "Drug B"],
        "batch_number": ["B1"],  # Unequal length
        "manufacturer": ["Mfg A", "Mfg B"],
        "nsq_result": ["Reason A", "Reason B"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        with pytest.raises(ValueError, match="do not match"):
            await service.ingest_file(path)
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_3_missing_required_fields_handled(db_session: AsyncSession):
    """Test 3: Missing required fields are skipped and tracked in error metrics."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": ["", f"Valid Drug {uniq}"],
        "batch_number": [f"B-{uniq}", ""],
        "manufacturer": [f"Mfg {uniq}", f"Mfg {uniq}"],
        "nsq_result": ["Reason", ""],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.records_total == 2
        assert stats.skipped == 2
        assert len(stats.errors) == 2
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_4_missing_dates_allowed(db_session: AsyncSession):
    """Test 4: Nullable manufacturing and expiry dates are successfully ingested."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug Null Dates {uniq}"],
        "batch_number": [f"BNULL-{uniq}"],
        "manufacturer": [f"Mfg Null Dates {uniq} Ltd"],
        "mfg_date": [None],
        "exp_date": [None],
        "nsq_result": ["Failed particulate test"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.alerts_created == 1
        assert stats.batches_created == 1
        assert stats.missing_mfg_dates == 1
        assert stats.missing_exp_dates == 1
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_5_expiry_before_mfg_handled_safely(db_session: AsyncSession):
    """Test 5: Records where exp < mfg keep the alert active but safely nullify contradictory date."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"B-INVDATE-{uniq}"
    payload = {
        "drug_name": [f"Drug Inv Date {uniq}"],
        "batch_number": [batch_num],
        "manufacturer": [f"Mfg Inv Date {uniq} Ltd"],
        "mfg_date": ["2025-06-01"],
        "exp_date": ["2024-05-01"],  # Contradictory date
        "nsq_result": ["Failed sterility test"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.date_anomalies == 1
        assert stats.alerts_created == 1
        assert stats.batches_created == 1

        # Check in DB that batch exists with nullified exp date
        stmt = select(Batch).where(Batch.batch_number == batch_num)
        res = await db_session.execute(stmt)
        batch = res.scalar_one()
        assert batch.expiry_date is None
        assert batch.manufacturing_date is not None
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_6_batch_normalization_is_deterministic(db_session: AsyncSession):
    """Test 6: Batch numbers with whitespace and casing are stored deterministically."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug Norm {uniq}"],
        "batch_number": [f"  ab - {uniq.lower()}  "],
        "manufacturer": [f"Mfg Norm {uniq} Ltd"],
        "nsq_result": ["Failed dissolution"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        await service.ingest_file(path, dry_run=False)

        stmt = select(Batch).where(Batch.batch_number == f"AB-{uniq}")
        res = await db_session.execute(stmt)
        batch = res.scalar_one()
        assert batch.batch_number == f"AB-{uniq}"
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_7_manufacturer_normalization(db_session: AsyncSession):
    """Test 7: M/s prefix is cleanly stripped from manufacturers."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug Mfg {uniq}"],
        "batch_number": [f"BMFG-{uniq}"],
        "manufacturer": [f"M/s Sun Pharma {uniq} Ltd."],
        "nsq_result": ["Failed assay"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        await service.ingest_file(path, dry_run=False)

        stmt = select(Manufacturer).where(Manufacturer.name == f"SUN PHARMA {uniq} LTD.")
        res = await db_session.execute(stmt)
        mfg = res.scalar_one()
        assert mfg.name == f"SUN PHARMA {uniq} LTD."
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_8_exact_duplicate_rows_no_duplicate_db_records(db_session: AsyncSession):
    """Test 8: Exact duplicate rows are deduplicated at DB layer."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug Dup {uniq}", f"Drug Dup {uniq}"],
        "batch_number": [f"BDUP-{uniq}", f"BDUP-{uniq}"],
        "manufacturer": [f"Mfg Dup {uniq} Ltd", f"Mfg Dup {uniq} Ltd"],
        "mfg_date": ["2025-01-01", "2025-01-01"],
        "exp_date": ["2027-01-01", "2027-01-01"],
        "nsq_result": ["Failed assay", "Failed assay"],
        "source_month": ["Jan-2025", "Jan-2025"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.records_total == 2
        assert stats.medicines_created == 1
        assert stats.medicines_existing == 1
        assert stats.batches_created == 1
        assert stats.batches_existing == 1
        assert stats.alerts_created == 1
        assert stats.alerts_existing == 1
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_9_duplicate_normalized_batch_identities(db_session: AsyncSession):
    """Test 9: Multiple alerts against the same batch reuse the batch entity."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug MultiAlert {uniq}", f"Drug MultiAlert {uniq}"],
        "batch_number": [f"BMULTI-{uniq}", f"BMULTI-{uniq}"],
        "manufacturer": [f"Mfg MultiAlert {uniq} Ltd", f"Mfg MultiAlert {uniq} Ltd"],
        "nsq_result": ["Reason 1 - Assay", "Reason 2 - Dissolution"],
        "source_month": ["Jan-2025", "Feb-2025"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.batches_created == 1
        assert stats.batches_existing == 1
        assert stats.alerts_created == 2
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_10_running_ingestion_twice_is_idempotent(db_session: AsyncSession):
    """Test 10: Running ingestion twice on the same dataset creates 0 new entities on second run."""
    uniq = uuid.uuid4().hex[:6].upper()
    payload = {
        "drug_name": [f"Drug Idem {uniq}"],
        "batch_number": [f"BIDEM-{uniq}"],
        "manufacturer": [f"Mfg Idem {uniq} Ltd"],
        "nsq_result": ["Failed dissolution"],
        "source_month": ["Jan-2025"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)

        # Run 1 (creates)
        stats1 = await service.ingest_file(path, dry_run=False)
        assert stats1.alerts_created == 1
        assert stats1.batches_created == 1

        # Run 2 (skips)
        stats2 = await service.ingest_file(path, dry_run=False)
        assert stats2.alerts_created == 0
        assert stats2.alerts_existing == 1
        assert stats2.batches_created == 0
        assert stats2.batches_existing == 1
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_11_dry_run_does_not_change_postgres(db_session: AsyncSession):
    """Test 11: Dry run rolls back transaction, leaving 0 database changes."""
    uniq = uuid.uuid4().hex[:6].upper()
    drug_name = f"Drug DryRun {uniq}"
    payload = {
        "drug_name": [drug_name],
        "batch_number": [f"BDRY-{uniq}"],
        "manufacturer": [f"Mfg DryRun {uniq} Ltd"],
        "nsq_result": ["Failed dissolution"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=True)

        assert stats.records_processed == 1
        assert stats.alerts_created == 1

        # Check DB to verify record was rolled back
        stmt = select(Medicine).where(Medicine.brand_name == drug_name)
        res = await db_session.execute(stmt)
        assert res.scalar_one_or_none() is None
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_12_commit_mode_inserts_expected_records(db_session: AsyncSession):
    """Test 12: Commit mode inserts and links all relational entities."""
    uniq = uuid.uuid4().hex[:6].upper()
    drug_name = f"Drug Commit {uniq}"
    batch_num = f"BCOMMIT-{uniq}"
    mfg_name = f"Mfg Commit {uniq} Ltd"
    payload = {
        "drug_name": [drug_name],
        "batch_number": [batch_num],
        "manufacturer": [mfg_name],
        "mfg_date": ["2025-01-01"],
        "exp_date": ["2027-01-01"],
        "nsq_result": ["Failed assay test"],
        "reporting_lab": ["State lab"],
        "reported_by": ["CDL Kolkata"],
        "source_month": ["Jan-2025"],
    }
    path = create_temp_aligned_json(payload)
    try:
        service = CDSCOIngestionService(db_session)
        stats = await service.ingest_file(path, dry_run=False)

        assert stats.alerts_created == 1

        # Query and verify relational links using eager loading
        from sqlalchemy.orm import selectinload

        stmt = (
            select(CDSCOAlert)
            .options(
                selectinload(CDSCOAlert.batch).selectinload(Batch.medicine),
                selectinload(CDSCOAlert.batch).selectinload(Batch.manufacturer),
            )
            .join(Batch, CDSCOAlert.batch_id == Batch.id)
            .where(Batch.batch_number == batch_num)
        )
        res = await db_session.execute(stmt)
        alert = res.scalar_one_or_none()

        assert alert is not None
        assert alert.batch.medicine.brand_name == drug_name.upper()
        assert alert.batch.manufacturer.name == mfg_name.upper()
        assert alert.testing_lab == "CDL Kolkata"
        assert alert.source_reference == "State lab"
    finally:
        Path(path).unlink()
