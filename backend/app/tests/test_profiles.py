"""State B history zones — P7 zones 2 and 3.

These answer the round-1 feedback: *"second class output which says cannot be
confirmed needs more attention as i personally many medicines may fall in that
category."*
"""

import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository
from app.services.profile_service import ProfileService


async def _alert(
    db: AsyncSession,
    *,
    drug: str,
    manufacturer: str,
    reason: str,
    batch: str,
    when: date,
) -> None:
    """Publish one alert for `drug` made by `manufacturer`."""
    med, _ = await MedicineRepository(db).get_or_create(drug)
    mfg, _ = await ManufacturerRepository(db).get_or_create(manufacturer)
    b, _ = await BatchRepository(db).get_or_create(
        batch_number=batch, medicine_id=med.id, manufacturer_id=mfg.id
    )
    src, _ = await SourceRepository(db).get_or_create(
        authority="CDSCO",
        document_name=f"Doc {batch}",
        file_hash=f"hash-{batch}",
    )
    await AlertRepository(db).get_or_create(
        batch_id=b.id,
        source_id=src.id,
        drug_name_reported=drug,
        manufacturer_reported=manufacturer,
        nsq_reason=reason,
        alert_date=when,
    )
    await db.commit()


@pytest.mark.asyncio
async def test_manufacturer_profile_counts_alerts_and_drugs(db_session: AsyncSession):
    """Zone 2 reports counts and dates — never a score or grade (I2a)."""
    uniq = uuid.uuid4().hex[:8].upper()
    maker = f"Zenex Pharma {uniq} Ltd"
    recent = date.today() - timedelta(days=30)

    for i, drug in enumerate([f"Drug A {uniq}", f"Drug B {uniq}", f"Drug A {uniq}"]):
        await _alert(
            db_session,
            drug=drug,
            manufacturer=maker,
            reason="Failed dissolution",
            batch=f"B{uniq}{i}",
            when=recent,
        )

    profile = await ProfileService(db_session).manufacturer_profile(maker)

    assert profile is not None
    assert profile.alert_count == 3
    assert profile.drugs_affected == 2
    assert profile.period_months == 24
    # The covered window is explicit so a count cannot be misread as all-time.
    assert profile.covered_from < profile.covered_to
    # Newest first.
    assert len(profile.alerts) == 3
    assert profile.alerts[0].drug


@pytest.mark.asyncio
async def test_unknown_manufacturer_is_none_not_a_clean_bill(db_session: AsyncSession):
    """A maker we cannot identify must NOT be reported as having no alerts.

    This is the difference between "we checked and found nothing" and "we could
    not check". Rendering the second as the first is a clean bill of health
    issued because a string did not match — the exact false reassurance
    Invariant I2 exists to prevent.
    """
    profile = await ProfileService(db_session).manufacturer_profile(
        f"Nonexistent Pharma {uuid.uuid4().hex[:8]} Ltd"
    )
    assert profile is None


@pytest.mark.asyncio
async def test_known_manufacturer_with_no_alerts_reports_zero(db_session: AsyncSession):
    """Zero alerts for an identified maker IS a signal, and is stated."""
    uniq = uuid.uuid4().hex[:8].upper()
    maker = f"Spotless Pharma {uniq} Ltd"
    # Present in the registry, but its only alert is outside the 24-month window.
    await _alert(
        db_session,
        drug=f"Old Drug {uniq}",
        manufacturer=maker,
        reason="Failed assay",
        batch=f"OLD{uniq}",
        when=date.today() - timedelta(days=365 * 5),
    )

    profile = await ProfileService(db_session).manufacturer_profile(maker)

    assert profile is not None, "an identified manufacturer must still get a profile"
    assert profile.alert_count == 0
    assert profile.alerts == []


@pytest.mark.asyncio
async def test_manufacturer_matches_on_entity_name_not_the_postal_address(
    db_session: AsyncSession,
):
    """CDSCO stores name + full address in one field, spelled inconsistently.

    A user typing the company name alone must still match, or Zone 2 silently
    reports zero for a manufacturer that has alerts on record.
    """
    uniq = uuid.uuid4().hex[:8].upper()
    entity = f"Argus Remedies {uniq} Pvt. Ltd."
    recent = date.today() - timedelta(days=20)

    # Same company, two filings, different address spellings.
    await _alert(
        db_session,
        drug=f"Drug X {uniq}",
        manufacturer=f"{entity}, Plot 4, Kashipur, Uttarakhand-244713",
        reason="Failed dissolution",
        batch=f"A{uniq}1",
        when=recent,
    )
    await _alert(
        db_session,
        drug=f"Drug Y {uniq}",
        manufacturer=f"{entity}, Plot 4. Kashipur, U S Nagar, UTTARAKHAND",
        reason="Failed assay",
        batch=f"A{uniq}2",
        when=recent,
    )

    profile = await ProfileService(db_session).manufacturer_profile(entity)

    assert profile is not None
    assert profile.alert_count == 2, "both filings should attribute to one entity"


@pytest.mark.asyncio
async def test_drug_profile_surfaces_the_recurring_reason(db_session: AsyncSession):
    """Zone 3's value is the pattern: one molecule, many makers, same failure."""
    uniq = uuid.uuid4().hex[:8].upper()
    drug = f"Telmisartan {uniq} IP 40 mg"
    recent = date.today() - timedelta(days=60)

    for i, (maker, reason) in enumerate(
        [
            (f"Maker One {uniq}", "Failed dissolution"),
            (f"Maker Two {uniq}", "Failed dissolution"),
            (f"Maker Three {uniq}", "Description"),
        ]
    ):
        await _alert(
            db_session,
            drug=drug,
            manufacturer=maker,
            reason=reason,
            batch=f"T{uniq}{i}",
            when=recent,
        )

    profile = await ProfileService(db_session).drug_profile(drug)

    assert profile is not None
    assert profile.alert_count == 3
    assert profile.manufacturer_count == 3
    assert profile.most_common_reason == "Failed dissolution"
    assert profile.reason_distribution["Failed dissolution"] == 2


@pytest.mark.asyncio
async def test_unknown_drug_is_none(db_session: AsyncSession):
    """Same rule as Zone 2 — an unrecognised medicine is not a clean one."""
    assert await ProfileService(db_session).drug_profile(f"Fake Drug {uuid.uuid4().hex}") is None


@pytest.mark.asyncio
async def test_state_b_returns_both_zones_in_one_response(
    client: AsyncClient, db_session: AsyncSession
):
    """Round2 §"Response shape change": zones come back with the verdict, not in
    follow-up round trips, so the <2s claim survives the enrichment."""
    uniq = uuid.uuid4().hex[:8].upper()
    drug = f"Inline Drug {uniq}"
    maker = f"Inline Pharma {uniq} Ltd"
    await _alert(
        db_session,
        drug=drug,
        manufacturer=maker,
        reason="Failed dissolution",
        batch=f"INL{uniq}",
        when=date.today() - timedelta(days=10),
    )

    response = await client.post(
        "/scan/verify",
        json={"batchNumber": f"UNSEEN-{uniq}", "drugName": drug, "manufacturer": maker},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "no_alert_on_record"
    assert data["coverage"] is not None
    assert data["manufacturerProfile"] is not None
    assert data["drugProfile"] is not None
    # Zone 4 stays null until the ML service exists — never a placeholder.
    assert data["packaging"] is None


@pytest.mark.asyncio
async def test_profiles_never_expose_a_score_or_grade(
    client: AsyncClient, db_session: AsyncSession
):
    """Invariant I2a: no rating for a named company or drug, in any field."""
    uniq = uuid.uuid4().hex[:8].upper()
    drug = f"Graded Drug {uniq}"
    maker = f"Graded Pharma {uniq} Ltd"
    await _alert(
        db_session,
        drug=drug,
        manufacturer=maker,
        reason="Failed assay",
        batch=f"GR{uniq}",
        when=date.today() - timedelta(days=5),
    )

    response = await client.post(
        "/scan/verify",
        json={"batchNumber": f"UNSEEN-{uniq}", "drugName": drug, "manufacturer": maker},
    )
    body = response.text.lower()
    for banned in ('"score"', '"rating"', '"grade"', '"risklevel"', '"riskscore"'):
        assert banned not in body, f"{banned} must never appear in a profile"
