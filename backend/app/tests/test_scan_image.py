"""Integration tests for POST /scan/image endpoint and ML client integration."""

import io
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image

from app.clients.ml_client import ExtractedFields, MLServiceUnavailableError


@pytest.fixture
def sample_jpeg_bytes() -> bytes:
    """Generate a minimal valid in-memory JPEG image."""
    img = Image.new("RGB", (120, 80), color=(240, 240, 240))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_scan_image_success_mocked_ml(client: AsyncClient, sample_jpeg_bytes: bytes):
    """Test POST /scan/image successfully parses uploaded photo and maps to frontend camelCase contract."""
    mock_fields = ExtractedFields(
        drug_name="AMOXICILLIN AND POTASSIUM CLAVULANATE",
        manufacturer="ABBOTT INDIA LTD",
        batch_number="AMX-8821",
        mfg_date="2025-01-01",
        exp_date="2027-01-01",
        confidence={
            "drugName": 0.94,
            "genericName": 0.91,
            "manufacturer": 0.95,
            "batchNumber": 0.99,
            "mfgDate": 0.92,
            "expDate": 0.90,
        },
        raw_text=["AMOXICILLIN 500MG", "B.NO. AMX-8821", "ABBOTT INDIA LTD"],
    )

    with patch(
        "app.routers.scan.ml_client.extract_fields", new_callable=AsyncMock
    ) as mock_extract:
        mock_extract.return_value = mock_fields

        response = await client.post(
            "/scan/image",
            files={"file": ("medicine_strip.jpg", sample_jpeg_bytes, "image/jpeg")},
        )

        assert response.status_code == 200
        data = response.json()

        assert "scanId" in data
        assert data["batchNumber"] == "AMX-8821"
        assert data["drugName"] == "AMOXICILLIN AND POTASSIUM CLAVULANATE"
        assert data["manufacturer"] == "ABBOTT INDIA LTD"
        assert data["mfgDate"] == "2025-01-01"
        assert data["expDate"] == "2027-01-01"
        assert data["confidence"]["batchNumber"] == 0.99
        assert len(data["rawText"]) == 3


@pytest.mark.asyncio
async def test_scan_image_invalid_magic_bytes_rejected(client: AsyncClient):
    """Test POST /scan/image rejects invalid non-image uploads with 422 Invalid Input."""
    invalid_bytes = b"This is not a real image file."

    response = await client.post(
        "/scan/image",
        files={"file": ("fake.jpg", invalid_bytes, "image/jpeg")},
    )

    assert response.status_code == 422
    assert "supported" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_scan_image_ml_service_unavailable(client: AsyncClient, sample_jpeg_bytes: bytes):
    """Test POST /scan/image handles ML service connection failure gracefully with 503."""
    with patch(
        "app.routers.scan.ml_client.extract_fields", new_callable=AsyncMock
    ) as mock_extract:
        mock_extract.side_effect = MLServiceUnavailableError(
            "The reader is unavailable right now.", status_code=503
        )

        response = await client.post(
            "/scan/image",
            files={"file": ("medicine.jpg", sample_jpeg_bytes, "image/jpeg")},
        )

        assert response.status_code == 503
        assert "unavailable" in response.json()["detail"].lower()
