"""Regressions for what the 100-user swarm found (2026-12-17). Each fails without its fix."""

import io
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from starlette.requests import Request

from app.core.client_ip import client_ip
from app.core.security import password_problem
from app.core.upload import UploadRejectedError, sanitise_image
from app.schemas.verification import ManualScanRequest


def _request(headers: dict[str, str]) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": ("10.0.0.9", 1234)})


def test_client_ip_ignores_spoofable_x_forwarded_for():
    """Rotating X-Forwarded-For bypassed every per-IP limit (0/25 logins throttled)."""
    assert client_ip(_request({"X-Forwarded-For": "1.2.3.4"})) == "10.0.0.9"
    assert client_ip(_request({"CF-Connecting-IP": "5.6.7.8", "X-Forwarded-For": "1.2.3.4"})) == (
        "5.6.7.8"
    )


@pytest.mark.parametrize("bad", ["AB\x00CD", "<img src=x onerror=alert(1)>", "🙂", "A;B"])
def test_batch_number_is_allowlisted(bad):
    """NUL crashed Postgres with a 500; markup and emoji were stored in scan history."""
    with pytest.raises(ValueError):
        ManualScanRequest(batch_number=bad)


def test_batch_number_is_nfkc_folded_and_invisible_characters_dropped():
    """A full-width recalled batch came back no_alert_on_record."""
    full_width = "".join(chr(ord(c) + 0xFEE0) for c in "T50182")
    assert ManualScanRequest(batch_number=full_width).batch_number == "T50182"
    assert ManualScanRequest(batch_number="AB​12").batch_number == "AB12"


@pytest.mark.asyncio
async def test_nul_in_free_text_is_a_422_not_a_500(client: AsyncClient):
    response = await client.get("/batches/search", params={"q": "para\x00cet"})
    assert response.status_code == 422


def test_decompression_bomb_is_rejected_not_a_500():
    """9000x9000 is past 2 x MAX_IMAGE_PIXELS: Pillow raises before decoding."""
    buf = io.BytesIO()
    Image.new("L", (9000, 9000)).save(buf, "PNG")
    with pytest.raises(UploadRejectedError):
        sanitise_image(buf.getvalue())


@pytest.mark.parametrize("weak", ["password1234", "aaaaaaaaaaaa", "qwerty@2024!", "india@123456"])
def test_common_passwords_with_suffixes_are_refused(weak):
    assert password_problem(weak) is not None


@pytest.mark.asyncio
async def test_a_guest_scan_is_readable_only_by_that_guest(client: AsyncClient):
    """Any guest holding a scan id could read it; now it needs the scanner's cookie."""
    created = await client.post("/scan/manual", json={"batchNumber": "ZZ9876543"})
    assert created.status_code == 200
    scan_id = created.json()["id"]
    assert "ac_guest" in created.cookies

    assert (await client.get(f"/scan/{scan_id}")).status_code == 200  # same guest
    client.cookies.clear()
    assert (await client.get(f"/scan/{scan_id}")).status_code == 404  # anyone else

    client.cookies.set("ac_guest", uuid.uuid4().hex)
    assert (await client.get(f"/scan/{scan_id}")).status_code == 404  # a different guest


@pytest.mark.asyncio
async def test_api_responses_carry_security_headers(client: AsyncClient):
    response = await client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_api_docs_default_off_outside_development(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "ENABLE_API_DOCS", None)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    assert settings.api_docs_enabled is False
    monkeypatch.setattr(settings, "ENABLE_API_DOCS", True)
    assert settings.api_docs_enabled is True
