"""Tests for Recall Analytics API endpoint (GET /batches/stats/recalls), state extraction, and zone mapping."""

from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.geo import (
    UNKNOWN_STATE,
    UNKNOWN_ZONE,
    extract_state,
    get_zone_for_state,
)
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.models.source import Source

# ---------------------------------------------------------------------------
# Unit Tests: State Extraction & Zone Mapping
# ---------------------------------------------------------------------------


def test_state_extraction_common_variants():
    """Test deterministic state extraction across diverse CDSCO naming variants."""
    assert (
        extract_state("M/S Abbott India Ltd, Village Katha, Baddi, District Solan (H.P.)")
        == "Himachal Pradesh"
    )
    assert (
        extract_state("Sun Pharma Laboratories Ltd., Plot 42, MIDC, Mumbai (M.H.)") == "Maharashtra"
    )
    assert extract_state("Cipla Ltd., Verna Industrial Estate, Goa - 403722") == "Goa"
    assert extract_state("Alkem Laboratories Ltd., Mandva, Gujarat") == "Gujarat"
    assert extract_state("Argon Remedies Pvt. Ltd., Sarverkhera, Kashipur, U.K.") == "Uttarakhand"
    assert extract_state("Pure & Cure Healthcare Pvt Ltd, Haridwar (Uttarakhand)") == "Uttarakhand"
    assert extract_state("Synokem Pharmaceuticals Ltd., SIDCUL, Haridwar") == "Uttarakhand"
    assert extract_state("Cadila Pharmaceuticals Ltd., Dholka, Ahmedabad, Gujarat") == "Gujarat"
    assert extract_state("Torrent Pharmaceuticals Ltd., Indrad, Mehsana") == "Gujarat"
    assert extract_state("Lupin Ltd., Pithampur, Madhya Pradesh") == "Madhya Pradesh"
    assert extract_state("Micro Labs Ltd., Veerasandra, Bengaluru, Karnataka") == "Karnataka"
    assert (
        extract_state("Aurobindo Pharma Ltd., Unit-VII, Jadcherla, Hyderabad, Telangana")
        == "Telangana"
    )
    assert extract_state("Hetero Labs Ltd., Jeedimetla, Hyderabad") == "Telangana"
    assert (
        extract_state("Dr. Reddy's Laboratories Ltd., Visakhapatnam, Andhra Pradesh")
        == "Andhra Pradesh"
    )
    assert extract_state("Glenmark Pharmaceuticals Ltd., Samardung, Sikkim") == "Sikkim"
    assert extract_state("Unichem Laboratories Ltd., Baddi (HP)-173205") == "Himachal Pradesh"
    assert extract_state("Aristo Pharmaceuticals Pvt. Ltd., Mandideep, M.P.") == "Madhya Pradesh"


def test_state_extraction_fallback_on_unspecified():
    """Test unknown or empty manufacturer strings fall back to 'Others / Unspecified'."""
    assert extract_state(None) == UNKNOWN_STATE
    assert extract_state("") == UNKNOWN_STATE
    assert extract_state("   ") == UNKNOWN_STATE
    assert extract_state("Unknown International Ltd.") == UNKNOWN_STATE


def test_zone_mapping_canonical():
    """Test CDSCO regulatory zone mapping for all defined zones."""
    assert get_zone_for_state("Himachal Pradesh") == "North"
    assert get_zone_for_state("Punjab") == "North"
    assert get_zone_for_state("Haryana") == "North"
    assert get_zone_for_state("Uttarakhand") == "North"
    assert get_zone_for_state("Uttar Pradesh") == "North"
    assert get_zone_for_state("Delhi") == "North"
    assert get_zone_for_state("Jammu & Kashmir") == "North"

    assert get_zone_for_state("Maharashtra") == "West"
    assert get_zone_for_state("Gujarat") == "West"
    assert get_zone_for_state("Goa") == "West"
    assert get_zone_for_state("Rajasthan") == "West"

    assert get_zone_for_state("Karnataka") == "South"
    assert get_zone_for_state("Tamil Nadu") == "South"
    assert get_zone_for_state("Telangana") == "South"
    assert get_zone_for_state("Andhra Pradesh") == "South"
    assert get_zone_for_state("Kerala") == "South"

    assert get_zone_for_state("West Bengal") == "East"
    assert get_zone_for_state("Bihar") == "East"
    assert get_zone_for_state("Odisha") == "East"

    assert get_zone_for_state("Madhya Pradesh") == "Central"
    assert get_zone_for_state("Chhattisgarh") == "Central"

    assert get_zone_for_state("Assam") == "North-East"
    assert get_zone_for_state("Sikkim") == "North-East"

    assert get_zone_for_state(UNKNOWN_STATE) == UNKNOWN_ZONE
    assert get_zone_for_state("FictionalState") == UNKNOWN_ZONE


# ---------------------------------------------------------------------------
# Integration Tests: GET /batches/stats/recalls
# ---------------------------------------------------------------------------


@pytest.fixture
async def seeded_recall_data(db_session: AsyncSession) -> None:
    """Seed test alerts spanning multiple months, states, and zones."""
    from sqlalchemy import text

    await db_session.execute(
        text("TRUNCATE cdsco_alerts, batches, medicines, manufacturers, sources CASCADE")
    )
    await db_session.commit()

    # Source
    src = Source(
        authority="CDSCO",
        document_name="Monthly NSQ Alerts Test",
        filename="test_alerts.json",
        file_hash="testhash12345",
    )
    db_session.add(src)
    await db_session.flush()

    # Manufacturers
    mfg_hp = Manufacturer(name="ABBOTT INDIA LTD, BADDI (H.P.)", state="Himachal Pradesh")
    mfg_gj = Manufacturer(name="CADILA HEALTHCARE, AHMEDABAD, GUJARAT", state="Gujarat")
    mfg_mh = Manufacturer(name="SUN PHARMA, TARAPUR, MAHARASHTRA", state="Maharashtra")
    mfg_unknown = Manufacturer(name="UNSPECIFIED LABS LTD", state=None)

    db_session.add_all([mfg_hp, mfg_gj, mfg_mh, mfg_unknown])
    await db_session.flush()

    # Medicines
    med1 = Medicine(brand_name="CALPOL 500", generic_name="Paracetamol")
    med2 = Medicine(brand_name="AUGMENTIN 625", generic_name="Amoxicillin + Clavulanate")
    med3 = Medicine(brand_name="PAN 40", generic_name="Pantoprazole")

    db_session.add_all([med1, med2, med3])
    await db_session.flush()

    # Batches
    b1 = Batch(batch_number="HP-001", medicine_id=med1.id, manufacturer_id=mfg_hp.id)
    b2 = Batch(batch_number="GJ-001", medicine_id=med2.id, manufacturer_id=mfg_gj.id)
    b3 = Batch(batch_number="MH-001", medicine_id=med3.id, manufacturer_id=mfg_mh.id)
    b4 = Batch(batch_number="UNK-001", medicine_id=med1.id, manufacturer_id=mfg_unknown.id)
    b5 = Batch(batch_number="GJ-002", medicine_id=med2.id, manufacturer_id=mfg_gj.id)

    db_session.add_all([b1, b2, b3, b4, b5])
    await db_session.flush()

    # Alerts with diverse dates
    alerts = [
        CDSCOAlert(
            batch_id=b1.id,
            source_id=src.id,
            drug_name_reported="CALPOL 500",
            manufacturer_reported="ABBOTT INDIA LTD, BADDI (H.P.)",
            nsq_reason="Assay failure",
            alert_date=date(2025, 1, 15),
        ),
        CDSCOAlert(
            batch_id=b2.id,
            source_id=src.id,
            drug_name_reported="AUGMENTIN 625",
            manufacturer_reported="CADILA HEALTHCARE, AHMEDABAD, GUJARAT",
            nsq_reason="Dissolution failure",
            alert_date=date(2025, 1, 20),
        ),
        CDSCOAlert(
            batch_id=b3.id,
            source_id=src.id,
            drug_name_reported="PAN 40",
            manufacturer_reported="SUN PHARMA, TARAPUR, MAHARASHTRA",
            nsq_reason="Disintegration failure",
            alert_date=date(2025, 2, 10),
        ),
        CDSCOAlert(
            batch_id=b4.id,
            source_id=src.id,
            drug_name_reported="CALPOL 500",
            manufacturer_reported="UNSPECIFIED LABS LTD",
            nsq_reason="Particulate matter",
            alert_date=date(2025, 2, 25),
        ),
        CDSCOAlert(
            batch_id=b5.id,
            source_id=src.id,
            drug_name_reported="AUGMENTIN 625",
            manufacturer_reported="CADILA HEALTHCARE, AHMEDABAD, GUJARAT",
            nsq_reason="Assay failure",
            alert_date=date(2025, 3, 5),
        ),
    ]
    db_session.add_all(alerts)
    await db_session.commit()


@pytest.mark.asyncio
async def test_get_recall_analytics_unfiltered(client: AsyncClient, seeded_recall_data: None):
    """Test GET /batches/stats/recalls returns 200 and complete aggregated metrics."""
    response = await client.get("/batches/stats/recalls")
    assert response.status_code == 200
    data = response.json()

    # Validate response schema top-level keys
    assert data["totalAlerts"] == 5
    assert data["dateRange"]["from"] == "2025-01-15"
    assert data["dateRange"]["to"] == "2025-03-05"

    # Monthly breakdown (chronological)
    monthly = data["monthly"]
    assert len(monthly) == 3
    assert monthly[0] == {"month": "2025-01", "count": 2}
    assert monthly[1] == {"month": "2025-02", "count": 2}
    assert monthly[2] == {"month": "2025-03", "count": 1}

    # By State
    by_state = {item["state"]: item for item in data["byState"]}
    assert by_state["Gujarat"]["count"] == 2
    assert by_state["Gujarat"]["zone"] == "West"
    assert by_state["Himachal Pradesh"]["count"] == 1
    assert by_state["Himachal Pradesh"]["zone"] == "North"
    assert by_state["Maharashtra"]["count"] == 1
    assert by_state["Maharashtra"]["zone"] == "West"
    assert by_state["Others / Unspecified"]["count"] == 1
    assert by_state["Others / Unspecified"]["zone"] == "Other"

    # By Zone
    by_zone = {item["zone"]: item["count"] for item in data["byZone"]}
    assert by_zone["West"] == 3  # Gujarat (2) + Maharashtra (1)
    assert by_zone["North"] == 1  # HP (1)
    assert by_zone["Other"] == 1  # Unspecified (1)

    # TimeSeries
    ts = data["timeSeries"]
    assert len(ts) == 5
    # Chronological check on timeSeries
    assert ts[0]["month"] == "2025-01"
    assert ts[-1]["month"] == "2025-03"


@pytest.mark.asyncio
async def test_get_recall_analytics_filter_by_state(client: AsyncClient, seeded_recall_data: None):
    """Test filtering by specific state."""
    response = await client.get("/batches/stats/recalls", params={"state": "Gujarat"})
    assert response.status_code == 200
    data = response.json()

    assert data["totalAlerts"] == 2
    assert len(data["byState"]) == 1
    assert data["byState"][0]["state"] == "Gujarat"
    assert len(data["byZone"]) == 1
    assert data["byZone"][0]["zone"] == "West"
    assert len(data["monthly"]) == 2  # 2025-01 (1) and 2025-03 (1)


@pytest.mark.asyncio
async def test_get_recall_analytics_filter_by_zone(client: AsyncClient, seeded_recall_data: None):
    """Test filtering by specific zone (case-insensitive)."""
    response = await client.get("/batches/stats/recalls", params={"zone": "north"})
    assert response.status_code == 200
    data = response.json()

    assert data["totalAlerts"] == 1
    assert data["byZone"][0]["zone"] == "North"
    assert data["byState"][0]["state"] == "Himachal Pradesh"


@pytest.mark.asyncio
async def test_get_recall_analytics_filter_by_date_range(
    client: AsyncClient, seeded_recall_data: None
):
    """Test filtering by date range (from / to)."""
    response = await client.get(
        "/batches/stats/recalls",
        params={"from": "2025-02-01", "to": "2025-02-28"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["totalAlerts"] == 2
    assert data["dateRange"]["from"] == "2025-02-01"
    assert data["dateRange"]["to"] == "2025-02-28"
    assert len(data["monthly"]) == 1
    assert data["monthly"][0]["month"] == "2025-02"


@pytest.mark.asyncio
async def test_get_recall_analytics_invalid_date_range(client: AsyncClient):
    """Test 'from' after 'to' returns 422 Invalid Input."""
    response = await client.get(
        "/batches/stats/recalls",
        params={"from": "2026-05-01", "to": "2025-01-01"},
    )
    assert response.status_code == 422
    assert "cannot be after" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_get_recall_analytics_invalid_zone(client: AsyncClient):
    """Test invalid zone string returns 422 Invalid Input."""
    response = await client.get(
        "/batches/stats/recalls",
        params={"zone": "Antarctica"},
    )
    assert response.status_code == 422
    assert "invalid zone" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_get_recall_analytics_empty_result_range(
    client: AsyncClient, seeded_recall_data: None
):
    """Test date filter matching 0 records returns clean empty structures without 500 error."""
    response = await client.get(
        "/batches/stats/recalls",
        params={"from": "2010-01-01", "to": "2010-12-31"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["totalAlerts"] == 0
    assert data["monthly"] == []
    assert data["byState"] == []
    assert data["byZone"] == []
    assert data["timeSeries"] == []


@pytest.mark.asyncio
async def test_no_regression_existing_batches_stats(client: AsyncClient, seeded_recall_data: None):
    """Test existing GET /batches/stats endpoint is intact and operational."""
    response = await client.get("/batches/stats")
    assert response.status_code == 200
    data = response.json()
    assert "alerts" in data
    assert "batchRecords" in data
    assert "scansPerformed" in data
    assert "batchesMonitored" in data
