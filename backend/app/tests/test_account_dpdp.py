"""DPDP export and erasure tests (CLAUDE.md §3.9).

These are legal obligations, so the tests check the two ways they fail in
practice: an export that quietly omits something, and a "deletion" that leaves
the data behind.

The erasure test asserts against the DATABASE, not against the API. Checking
that `GET /scan/history` returns 401 afterwards would pass just as happily if
every row were still sitting in Postgres.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import export_limiter, login_account_limiter, login_ip_limiter
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.models.monitoring import MonitoredBatch, UserAlert
from app.models.source import Source
from app.models.user import PasswordResetToken, RefreshToken, User
from app.models.verification_log import VerificationLog
from app.services.alert_service import AlertService

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()
    export_limiter._events.clear()
    yield
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()
    export_limiter._events.clear()


async def _register(client: AsyncClient, prefix: str) -> str:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/auth/register",
        json={"name": "Data Subject", "email": email, "password": GOOD_PASSWORD, "role": "patient"},
    )
    assert response.status_code == 201
    return email


async def _seed_alert_for(client: AsyncClient, db: AsyncSession, batch_number: str) -> None:
    """Give the signed-in user a scan, an enrolment and a delivered alert."""
    assert (
        await client.post("/scan/manual", json={"batchNumber": batch_number})
    ).status_code == 200

    suffix = uuid.uuid4().hex[:8]
    medicine = Medicine(brand_name=f"EXPORTOL {suffix}")
    manufacturer = Manufacturer(name=f"EXPORT PHARMA {suffix}")
    db.add_all([medicine, manufacturer])
    await db.flush()

    batch = Batch(
        batch_number=batch_number, medicine_id=medicine.id, manufacturer_id=manufacturer.id
    )
    source = Source(
        authority="CDSCO",
        document_name=f"NSQ {suffix}",
        file_hash=uuid.uuid4().hex,
        ingested_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add_all([batch, source])
    await db.flush()
    db.add(
        CDSCOAlert(
            batch_id=batch.id,
            source_id=source.id,
            drug_name_reported=medicine.brand_name,
            manufacturer_reported=manufacturer.name,
            nsq_reason="Failed dissolution test",
            alert_date=date(2026, 8, 1),
        )
    )
    await db.commit()

    assert await AlertService(db).sweep() == 1
    await db.commit()


@pytest.mark.asyncio
async def test_export_contains_every_category_we_hold(
    client: AsyncClient, db_session: AsyncSession
):
    """A complete export: profile, scans, monitored batches and alerts."""
    await _register(client, "exporter")
    await _seed_alert_for(client, db_session, "EXP-BATCH-001")

    response = await client.get("/account/export")
    assert response.status_code == 200
    body = response.json()

    assert body["account"]["email"].endswith("@example.com")
    assert len(body["scans"]) == 1
    assert body["scans"][0]["batchNumber"] == "EXP-BATCH-001"
    assert len(body["monitoredBatches"]) == 1
    assert body["monitoredBatches"][0]["batchNumber"] == "EXP-BATCH-001"
    assert len(body["alerts"]) == 1
    assert body["alerts"][0]["nsqReason"] == "Failed dissolution test"
    assert body["truncated"] is False
    assert body["notice"]


@pytest.mark.asyncio
async def test_export_never_contains_credential_material(
    client: AsyncClient, db_session: AsyncSession
):
    """The file the user downloads must carry no digests of any kind.

    "Everything we hold about you" is not "every column in your rows". A
    password or token digest in a downloadable file is a risk we would be
    creating, not a right we would be honouring.
    """
    await _register(client, "nocreds")
    await _seed_alert_for(client, db_session, "EXP-BATCH-002")

    raw = (await client.get("/account/export")).text.lower()

    for forbidden in ("password", "token", "hash", "secret"):
        assert forbidden not in raw.replace(
            "passwords and session tokens", ""
        ), f"{forbidden!r} appears in the export payload"


@pytest.mark.asyncio
async def test_export_is_owner_scoped(client: AsyncClient, db_session: AsyncSession):
    """There is no account id to tamper with — you get your own data or none."""
    await _register(client, "owner")
    await _seed_alert_for(client, db_session, "EXP-BATCH-003")

    await _register(client, "other")
    body = (await client.get("/account/export")).json()

    assert body["scans"] == []
    assert body["monitoredBatches"] == []
    assert body["alerts"] == []


@pytest.mark.asyncio
async def test_export_requires_a_session(client: AsyncClient):
    assert (await client.get("/account/export")).status_code == 401


@pytest.mark.asyncio
async def test_delete_requires_the_correct_password(client: AsyncClient):
    """A session cookie alone is not authority for something irreversible."""
    await _register(client, "wrongpw")

    response = await client.request(
        "DELETE", "/account", json={"password": "not-the-right-password"}
    )
    assert response.status_code == 401

    # Still signed in, still there.
    assert (await client.get("/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_delete_erases_every_trace(client: AsyncClient, db_session: AsyncSession):
    """The important one: assert against the database, not the API.

    A soft delete would pass an API-level test and fail the obligation.
    """
    email = await _register(client, "erasure")
    await _seed_alert_for(client, db_session, "EXP-BATCH-004")

    user = (await db_session.execute(select(User).where(User.email == email))).scalar_one()
    user_id = user.id

    async def count(model, column) -> int:
        stmt = select(func.count()).select_from(model).where(column == user_id)
        return int((await db_session.execute(stmt)).scalar_one())

    # Everything exists before deletion, or the test proves nothing.
    assert await count(VerificationLog, VerificationLog.user_id) == 1
    assert await count(MonitoredBatch, MonitoredBatch.user_id) == 1
    assert await count(UserAlert, UserAlert.user_id) == 1
    assert await count(RefreshToken, RefreshToken.user_id) >= 1

    response = await client.request("DELETE", "/account", json={"password": GOOD_PASSWORD})
    assert response.status_code == 204

    db_session.expire_all()

    assert await count(VerificationLog, VerificationLog.user_id) == 0, "scan history survived"
    assert await count(MonitoredBatch, MonitoredBatch.user_id) == 0, "enrolments survived"
    assert await count(UserAlert, UserAlert.user_id) == 0, "delivered alerts survived"
    assert await count(RefreshToken, RefreshToken.user_id) == 0, "sessions survived"
    assert await count(PasswordResetToken, PasswordResetToken.user_id) == 0
    assert (
        await db_session.execute(select(func.count()).select_from(User).where(User.id == user_id))
    ).scalar_one() == 0, "the account row survived"


@pytest.mark.asyncio
async def test_deleted_account_cannot_sign_in_again(client: AsyncClient):
    """And the credentials stop working, rather than 500-ing on a missing row."""
    email = await _register(client, "gone")
    assert (
        await client.request("DELETE", "/account", json={"password": GOOD_PASSWORD})
    ).status_code == 204

    response = await client.post("/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_delete_requires_a_session(client: AsyncClient):
    response = await client.request("DELETE", "/account", json={"password": GOOD_PASSWORD})
    assert response.status_code == 401
