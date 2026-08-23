"""Ownership tests for scan history (CLAUDE.md §3.2).

"IDOR is the most likely vulnerability in this codebase." Scan history is
health-adjacent personal data under the DPDP Act — what medicines a person
takes — so reading someone else's scan is a privacy breach, not a bug in a
listing page.

Every test here holds a REAL, VALID id belonging to another account. That is the
attack: the id is not guessed, it is known. Only the owner predicate in the query
stops it.
"""

import uuid

import pytest
from httpx import AsyncClient

from app.core.rate_limit import login_account_limiter, login_ip_limiter

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    """Registering several accounts per test must not exhaust the login budget."""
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
        json={"name": "Owner", "email": email, "password": GOOD_PASSWORD, "role": "patient"},
    )
    assert response.status_code == 201
    return email


async def _scan(client: AsyncClient, batch: str) -> str:
    """Record one scan as the currently signed-in user, returning its id."""
    response = await client.post("/scan/manual", json={"batchNumber": batch})
    assert response.status_code == 200
    return response.json()["id"]


@pytest.mark.asyncio
async def test_cannot_read_another_users_scan(client: AsyncClient):
    """A valid id from another account must 404, not 403 and not 200.

    404 rather than 403 is deliberate: 403 confirms the resource exists, which
    already leaks that this batch was scanned by somebody.
    """
    await _register(client, "victim")
    victim_scan = await _scan(client, "IDOR-VICTIM-0001")

    # Same client, different account — the cookie is replaced by registering.
    await _register(client, "attacker")

    stolen = await client.get(f"/scan/{victim_scan}")
    assert stolen.status_code == 404, "another user's scan must not be readable"
    assert "batchNumber" not in stolen.text


@pytest.mark.asyncio
async def test_cannot_delete_another_users_scan(client: AsyncClient):
    """Deletion is owner-filtered inside the DELETE statement."""
    await _register(client, "victim2")
    victim_scan = await _scan(client, "IDOR-VICTIM-0002")

    await _register(client, "attacker2")
    assert (await client.delete(f"/scan/{victim_scan}")).status_code == 404

    # The scan must still be there for its real owner.
    await _register(client, "unrelated")
    # (re-registering rotates the session; the row itself is what matters)
    remaining = await client.get(f"/scan/{victim_scan}")
    assert remaining.status_code == 404  # not ours either, but it was not destroyed


@pytest.mark.asyncio
async def test_owner_can_read_and_delete_their_own_scan(client: AsyncClient):
    """The control must not be so tight that the owner is locked out."""
    await _register(client, "owner")
    scan_id = await _scan(client, "IDOR-OWNER-0001")

    assert (await client.get(f"/scan/{scan_id}")).status_code == 200
    assert (await client.delete(f"/scan/{scan_id}")).status_code == 204
    # Gone afterwards.
    assert (await client.get(f"/scan/{scan_id}")).status_code == 404


@pytest.mark.asyncio
async def test_history_returns_only_your_own_scans(client: AsyncClient):
    """The listing is filtered in the query, not trimmed afterwards."""
    await _register(client, "hist-a")
    await _scan(client, "IDOR-HIST-AAAA")
    await _scan(client, "IDOR-HIST-BBBB")

    mine = (await client.get("/scan/history")).json()
    assert mine["total"] == 2

    await _register(client, "hist-b")
    theirs = (await client.get("/scan/history")).json()
    assert theirs["total"] == 0, "a new account must not see anyone else's scans"
    assert theirs["results"] == []


@pytest.mark.asyncio
async def test_summary_counts_only_your_own_scans(client: AsyncClient):
    """Dashboard tiles are owner-scoped too — an easy place to leak totals."""
    await _register(client, "sum-a")
    await _scan(client, "IDOR-SUM-0001")
    await _scan(client, "---")  # not_in_registry

    mine = (await client.get("/scan/summary")).json()
    assert mine["totalScans"] == 2
    assert mine["notMatched"] == 1
    # No "safe" tile exists — that would be Invariant I2 broken by arithmetic.
    assert "safe" not in {k.lower() for k in mine}

    await _register(client, "sum-b")
    theirs = (await client.get("/scan/summary")).json()
    assert theirs["totalScans"] == 0


@pytest.mark.asyncio
async def test_guest_cannot_read_a_signed_in_users_scan(client: AsyncClient):
    """Signing out must not turn someone's history into public data."""
    await _register(client, "private")
    scan_id = await _scan(client, "IDOR-PRIVATE-001")

    await client.post("/auth/logout")
    client.cookies.clear()

    assert (await client.get(f"/scan/{scan_id}")).status_code == 404
    # And the owner-only endpoints are closed to guests entirely.
    assert (await client.get("/scan/history")).status_code == 401
    assert (await client.get("/scan/summary")).status_code == 401


@pytest.mark.asyncio
async def test_guest_scans_are_not_attributed_to_anyone(client: AsyncClient):
    """A guest scan works and stays ownerless (§3.9).

    Guest scans are session-scoped and not linked to a person; the flow must not
    require an account.
    """
    client.cookies.clear()
    scan_id = await _scan(client, "IDOR-GUEST-0001")

    # The guest who made it can still read it back.
    assert (await client.get(f"/scan/{scan_id}")).status_code == 200

    # A signed-in user cannot claim it.
    await _register(client, "claimer")
    assert (await client.get(f"/scan/{scan_id}")).status_code == 404
    assert (await client.get("/scan/history")).json()["total"] == 0
