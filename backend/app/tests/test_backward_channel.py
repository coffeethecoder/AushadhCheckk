"""Backward-channel tests (L5) — enrolment, fan-out, inbox and ownership.

This is the differentiator, so the tests cover the behaviour that makes it
trustworthy rather than just the happy path:

- a user is notified about an alert published AFTER they scanned
- a user is NOT notified twice about a recall they already saw on screen
- the sweep is idempotent, so a re-ingest does not re-notify
- one user can never read, read-mark or dismiss another user's alert
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import login_account_limiter, login_ip_limiter
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.models.source import Source
from app.services.alert_service import AlertService

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    """Several registrations per test must not exhaust the login budget."""
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()
    yield
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()


async def _register(client: AsyncClient, prefix: str) -> str:
    """Create an account, leaving `client` signed in as it."""
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/auth/register",
        json={"name": "Scanner", "email": email, "password": GOOD_PASSWORD, "role": "patient"},
    )
    assert response.status_code == 201
    return email


async def _login(client: AsyncClient, email: str) -> None:
    response = await client.post("/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    assert response.status_code == 200


async def _publish_alert(
    db: AsyncSession,
    batch_number: str,
    *,
    ingested_at: datetime,
    reason: str = "Failed dissolution test",
) -> CDSCOAlert:
    """Insert a published alert for `batch_number`, ingested at a given time.

    `ingested_at` is the lever the whole backward channel turns on: the sweep
    only notifies about alerts whose source document arrived after the user
    enrolled.
    """
    suffix = uuid.uuid4().hex[:8]
    medicine = Medicine(brand_name=f"TESTOL 500 {suffix}")
    manufacturer = Manufacturer(name=f"TEST PHARMA {suffix}")
    db.add_all([medicine, manufacturer])
    await db.flush()

    batch = Batch(
        batch_number=batch_number,
        medicine_id=medicine.id,
        manufacturer_id=manufacturer.id,
    )
    source = Source(
        authority="CDSCO",
        document_name=f"NSQ Alert {suffix}",
        file_hash=uuid.uuid4().hex,
        ingested_at=ingested_at,
    )
    db.add_all([batch, source])
    await db.flush()

    alert = CDSCOAlert(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=medicine.brand_name,
        manufacturer_reported=manufacturer.name,
        nsq_reason=reason,
        alert_date=date(2026, 8, 1),
    )
    db.add(alert)
    await db.commit()
    return alert


@pytest.mark.asyncio
async def test_scan_enrols_signed_in_user(client: AsyncClient):
    """A signed-in user's scan is monitored automatically (Round2 §Zone 5)."""
    await _register(client, "enrol")

    response = await client.post("/scan/manual", json={"batchNumber": "BC-ENROL-001"})
    assert response.status_code == 200

    monitoring = response.json()["monitoring"]
    assert monitoring["enrolled"] is True
    assert monitoring["monitoredBatchCount"] >= 1


@pytest.mark.asyncio
async def test_guest_scan_is_not_enrolled(client: AsyncClient):
    """A guest has nobody to notify, so nothing is registered against them."""
    response = await client.post("/scan/manual", json={"batchNumber": "BC-GUEST-001"})
    assert response.status_code == 200
    assert response.json()["monitoring"]["enrolled"] is False


@pytest.mark.asyncio
async def test_unparseable_batch_is_not_enrolled(client: AsyncClient):
    """Watching "---" would promise a notification that can never arrive."""
    await _register(client, "junk")

    response = await client.post("/scan/manual", json={"batchNumber": "---"})
    assert response.status_code == 200
    assert response.json()["verdict"] == "not_in_registry"
    assert response.json()["monitoring"]["enrolled"] is False


@pytest.mark.asyncio
async def test_alert_published_after_scan_reaches_the_user(
    client: AsyncClient, db_session: AsyncSession
):
    """The whole point: scan today, be told when the alert lands next month."""
    await _register(client, "notified")
    scan = await client.post("/scan/manual", json={"batchNumber": "BC-LATER-001"})
    assert scan.status_code == 200
    assert scan.json()["verdict"] == "no_alert_on_record"

    # CDSCO publishes, and we ingest it — after the scan.
    await _publish_alert(
        db_session,
        "BC-LATER-001",
        ingested_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    delivered = await AlertService(db_session).sweep()
    await db_session.commit()
    assert delivered == 1

    inbox = await client.get("/alerts")
    assert inbox.status_code == 200
    alerts = inbox.json()
    assert len(alerts) == 1
    assert alerts[0]["batchNumber"] == "BC-LATER-001"
    assert alerts[0]["nsqReason"] == "Failed dissolution test"
    assert alerts[0]["read"] is False

    count = await client.get("/alerts/unread-count")
    assert count.json()["count"] == 1


@pytest.mark.asyncio
async def test_already_published_alert_does_not_double_notify(
    client: AsyncClient, db_session: AsyncSession
):
    """A recall shown on screen must not also arrive as a notification.

    The user already saw it in State A. Telling them again reads as a second,
    new recall, which is worse than saying nothing.
    """
    await _publish_alert(
        db_session,
        "BC-KNOWN-001",
        ingested_at=datetime.now(UTC) - timedelta(days=1),
    )

    await _register(client, "already")
    scan = await client.post("/scan/manual", json={"batchNumber": "BC-KNOWN-001"})
    assert scan.status_code == 200
    assert scan.json()["verdict"] == "recalled"

    delivered = await AlertService(db_session).sweep()
    await db_session.commit()
    assert delivered == 0

    inbox = await client.get("/alerts")
    assert inbox.json() == []


@pytest.mark.asyncio
async def test_sweep_is_idempotent(client: AsyncClient, db_session: AsyncSession):
    """Re-ingesting the same document must notify nobody a second time."""
    await _register(client, "idempotent")
    await client.post("/scan/manual", json={"batchNumber": "BC-REPEAT-001"})

    await _publish_alert(
        db_session,
        "BC-REPEAT-001",
        ingested_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    service = AlertService(db_session)
    first = await service.sweep()
    await db_session.commit()
    second = await service.sweep()
    await db_session.commit()

    assert first == 1
    assert second == 0
    assert len((await client.get("/alerts")).json()) == 1


@pytest.mark.asyncio
async def test_read_and_dismiss(client: AsyncClient, db_session: AsyncSession):
    """Read clears the bell; dismiss hides the alert without deleting it."""
    await _register(client, "readstate")
    await client.post("/scan/manual", json={"batchNumber": "BC-READ-001"})
    await _publish_alert(
        db_session, "BC-READ-001", ingested_at=datetime.now(UTC) + timedelta(minutes=5)
    )
    await AlertService(db_session).sweep()
    await db_session.commit()

    alert_id = (await client.get("/alerts")).json()[0]["id"]

    assert (await client.patch(f"/alerts/{alert_id}/read")).status_code == 204
    assert (await client.get("/alerts/unread-count")).json()["count"] == 0
    # A repeat click is a success, not a 404.
    assert (await client.patch(f"/alerts/{alert_id}/read")).status_code == 204

    assert (await client.patch(f"/alerts/{alert_id}/dismiss")).status_code == 204
    assert (await client.get("/alerts")).json() == []

    # Dismissed, not deleted — so the next sweep cannot re-deliver it.
    redelivered = await AlertService(db_session).sweep()
    await db_session.commit()
    assert redelivered == 0


@pytest.mark.asyncio
async def test_monitor_endpoint_is_idempotent(client: AsyncClient):
    """The explicit Zone 5 CTA succeeds whether or not enrolment already exists."""
    await _register(client, "cta")
    scan_id = (await client.post("/scan/manual", json={"batchNumber": "BC-CTA-001"})).json()["id"]

    first = await client.post(f"/scan/{scan_id}/monitor")
    second = await client.post(f"/scan/{scan_id}/monitor")

    assert first.status_code == 200
    assert first.json() == {"enrolled": True}
    assert second.status_code == 200


@pytest.mark.asyncio
async def test_guest_cannot_monitor(client: AsyncClient):
    """Enrolment needs an account — there is nobody to notify otherwise."""
    scan_id = (await client.post("/scan/manual", json={"batchNumber": "BC-ANON-001"})).json()["id"]
    assert (await client.post(f"/scan/{scan_id}/monitor")).status_code == 401


# ---------------------------------------------------------------------------
# Ownership. Same reasoning as test_idor.py: the id is real and known, and only
# the owner predicate in the query stops it being used.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cannot_read_another_users_alerts(client: AsyncClient, db_session: AsyncSession):
    """An alert inbox is health-adjacent personal data. It is owner-scoped."""
    victim_email = await _register(client, "victim")
    await client.post("/scan/manual", json={"batchNumber": "BC-VICTIM-001"})
    await _publish_alert(
        db_session, "BC-VICTIM-001", ingested_at=datetime.now(UTC) + timedelta(minutes=5)
    )
    await AlertService(db_session).sweep()
    await db_session.commit()

    await _login(client, victim_email)
    victim_alert_id = (await client.get("/alerts")).json()[0]["id"]

    # Switch to a different account holding the victim's real alert id.
    await _register(client, "attacker")

    assert (await client.get("/alerts")).json() == []
    assert (await client.patch(f"/alerts/{victim_alert_id}/read")).status_code == 404
    assert (await client.patch(f"/alerts/{victim_alert_id}/dismiss")).status_code == 404

    # And the victim's alert is untouched.
    await _login(client, victim_email)
    assert (await client.get("/alerts")).json()[0]["read"] is False


@pytest.mark.asyncio
async def test_cannot_monitor_another_users_scan(client: AsyncClient):
    """Enrolling someone else's scan is a 404, not a 403 — 403 confirms it exists."""
    await _register(client, "owner")
    scan_id = (await client.post("/scan/manual", json={"batchNumber": "BC-OWNED-001"})).json()["id"]

    await _register(client, "intruder")
    assert (await client.post(f"/scan/{scan_id}/monitor")).status_code == 404


@pytest.mark.asyncio
async def test_unread_count_is_zero_for_guest(client: AsyncClient):
    """The header renders for everyone; a 401 here would just be noise."""
    response = await client.get("/alerts/unread-count")
    assert response.status_code == 200
    assert response.json() == {"count": 0}
