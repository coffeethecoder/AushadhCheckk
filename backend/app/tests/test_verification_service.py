"""Tests for Phase 2C deterministic verification service."""

import uuid
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.verification_log import VerificationLog
from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.verification import VerificationRequest, VerificationVerdict
from app.services.verification_service import VerificationService


@pytest.mark.asyncio
async def test_1_recalled_batch_returns_recalled_verdict(db_session: AsyncSession):
    """Test 1: Existing recalled batch returns RECALLED with full alert details."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"REC-{uniq}"

    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)
    src_repo = SourceRepository(db_session)
    alert_repo = AlertRepository(db_session)

    med, _ = await med_repo.get_or_create(f"Recalled Drug {uniq}")
    mfg, _ = await mfg_repo.get_or_create(f"Recalled Pharma {uniq} Ltd")
    batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
        manufacturing_date=date(2025, 1, 1),
        expiry_date=date(2027, 1, 1),
    )
    source, _ = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=f"Recall Document {uniq}.pdf",
        pdf_url="https://cdsco.gov.in/test.pdf",
        file_hash=f"hash-{uniq}",
        month_year="Jan-2025",
    )
    _alert, _ = await alert_repo.get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=med.brand_name,
        manufacturer_reported=mfg.name,
        nsq_reason="Failed active ingredient dissolution test",
        alert_date=date(2025, 1, 31),
        testing_lab="Central Drugs Laboratory, Kolkata",
        source_page=4,
        source_reference="CDSCO/NSQ/2025/01",
    )
    await db_session.commit()

    service = VerificationService(db_session)
    response = await service.verify(VerificationRequest(batch_number=batch_num))

    assert response.verdict == VerificationVerdict.RECALLED
    assert response.batch_number == batch_num
    assert response.drug_name == med.brand_name
    assert response.manufacturer == mfg.name
    # State A carries the matched registry record, with its provenance (I7).
    assert response.matched_record is not None
    assert response.matched_record.nsq_reason == "Failed active ingredient dissolution test"
    assert response.matched_record.testing_lab == "Central Drugs Laboratory, Kolkata"
    assert response.matched_record.alert_published_at.date() == date(2025, 1, 31)
    assert response.matched_record.source.page_number == 4
    assert response.id is not None


@pytest.mark.asyncio
async def test_2_unknown_batch_returns_no_alert_on_record(db_session: AsyncSession):
    """Test 2: An unmatched batch is `no_alert_on_record`, not a fourth state.

    Work Breakdown §444: no exact batch match -> `no_alert_on_record`. This is
    the common case, and it must never read as a safety guarantee (I2).
    """
    uniq = uuid.uuid4().hex[:8].upper()
    unknown_batch = f"UNKNOWN-{uniq}"

    service = VerificationService(db_session)
    response = await service.verify(VerificationRequest(batch_number=unknown_batch))

    assert response.verdict == VerificationVerdict.NO_ALERT_ON_RECORD
    assert response.batch_number == unknown_batch
    assert response.matched_record is None
    # State B quantifies the search that was performed.
    assert response.coverage is not None


@pytest.mark.asyncio
async def test_3_existing_batch_without_alert_returns_no_alert_on_record(db_session: AsyncSession):
    """Test 3: A known batch carrying no published alert is also `no_alert_on_record`."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"CLEAN-{uniq}"

    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)

    med, _ = await med_repo.get_or_create(f"Clean Drug {uniq}")
    mfg, _ = await mfg_repo.get_or_create(f"Clean Pharma {uniq} Ltd")
    _batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
        manufacturing_date=date(2025, 1, 1),
        expiry_date=date(2027, 1, 1),
    )
    await db_session.commit()

    service = VerificationService(db_session)
    response = await service.verify(VerificationRequest(batch_number=batch_num))

    assert response.verdict == VerificationVerdict.NO_ALERT_ON_RECORD
    assert response.batch_number == batch_num
    assert response.drug_name == med.brand_name
    assert response.matched_record is None
    assert response.coverage is not None


@pytest.mark.asyncio
async def test_4_missing_or_empty_batch_returns_not_in_registry(db_session: AsyncSession):
    """Test 4: An unusable batch number is `not_in_registry` — no search happened.

    Work Breakdown §445. This is distinct from `no_alert_on_record`, which means
    a search ran and returned nothing.
    """
    service = VerificationService(db_session)

    # Empty string
    res1 = await service.verify(VerificationRequest(batch_number=""))
    assert res1.verdict == VerificationVerdict.NOT_IN_REGISTRY
    assert res1.matched_record is None

    # Spaces only
    res2 = await service.verify(VerificationRequest(batch_number="   "))
    assert res2.verdict == VerificationVerdict.NOT_IN_REGISTRY

    # Direct dict invocation with empty
    res3 = await service.verify({"batch_number": ""})
    assert res3.verdict == VerificationVerdict.NOT_IN_REGISTRY


@pytest.mark.asyncio
async def test_5_normalization_in_verification(db_session: AsyncSession):
    """Test 5: Batch with spaces and lowercase matches exact normalized registry record."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"NORM-{uniq}"

    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)
    src_repo = SourceRepository(db_session)
    alert_repo = AlertRepository(db_session)

    med, _ = await med_repo.get_or_create(f"Norm Drug {uniq}")
    mfg, _ = await mfg_repo.get_or_create(f"Norm Pharma {uniq} Ltd")
    batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    source, _ = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=f"Norm Doc {uniq}",
        file_hash=f"norm-hash-{uniq}",
    )
    _alert, _ = await alert_repo.get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=med.brand_name,
        manufacturer_reported=mfg.name,
        nsq_reason="Failed assay",
        alert_date=date(2025, 2, 1),
    )
    await db_session.commit()

    service = VerificationService(db_session)
    # Search with messy whitespace and lowercase
    response = await service.verify(f"  norm - {uniq.lower()}  ")

    assert response.verdict == VerificationVerdict.RECALLED
    assert response.batch_number == batch_num


@pytest.mark.asyncio
async def test_6_audit_logging_recorded_in_database(db_session: AsyncSession):
    """Test 6: Every verification query writes an immutable record to verification_logs."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"AUDIT-{uniq}"

    service = VerificationService(db_session)
    response = await service.verify(
        VerificationRequest(
            batch_number=batch_num,
            drug_name="Audit Drug",
            manufacturer="Audit Pharma",
            ocr_confidence=0.95,
        )
    )

    # The response id IS the audit-log id, so a result is always traceable to
    # the query that produced it.
    assert response.id is not None

    stmt = select(VerificationLog).where(VerificationLog.id == response.id)
    res = await db_session.execute(stmt)
    log = res.scalar_one_or_none()

    assert log is not None
    assert log.batch_input == batch_num
    assert log.verdict == VerificationVerdict.NO_ALERT_ON_RECORD.value
    assert log.ocr_confidence == 0.95
