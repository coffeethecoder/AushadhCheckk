"""Tests for ML service OCR endpoints."""

import io
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.main import app


@pytest.mark.asyncio
async def test_ml_health_endpoint():
    """Test GET /health returns 200 OK."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_ml_extract_endpoint_success():
    """Test POST /extract with valid image returns extracted medicine fields."""
    mock_extracted = {
        "drug_name": "PARACETAMOL TABLETS IP 500MG",
        "generic_name": "Paracetamol 500mg",
        "composition": [
            {
                "name": "Paracetamol",
                "strength": "500MG",
                "confidence": 0.95,
                "source": "scispacy",
            }
        ],
        "mfg_name": "CIPLA LTD",
        "batch_number": "PCT-2401",
        "mfg_date": "2025-01-01",
        "exp_date": "2027-01-01",
        "confidence": {
            "drug_name": 0.95,
            "generic_name": 0.92,
            "mfg_name": 0.94,
            "batch_number": 0.98,
            "mfg_date": 0.90,
            "exp_date": 0.89,
        },
        "raw_text": [
            "PARACETAMOL TABLETS IP 500MG",
            "B.NO. PCT-2401",
            "MFG. 01/2025",
            "EXP. 01/2027",
            "CIPLA LTD",
        ],
    }

    # Create dummy image in memory
    img = Image.new("RGB", (100, 100), color="white")
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format="JPEG")
    img_bytes = img_byte_arr.getvalue()

    transport = ASGITransport(app=app)
    with patch(
        "app.ocr.field_extraction.extract_medicine_info", return_value=mock_extracted
    ):
        async with AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.post(
                "/extract",
                files={"file": ("med_sample.jpg", img_bytes, "image/jpeg")},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["drug_name"] == "PARACETAMOL TABLETS IP 500MG"
            assert data["mfg_name"] == "CIPLA LTD"
            assert data["batch_number"] == "PCT-2401"
            assert data["mfg_date"] == "2025-01-01"
            assert data["exp_date"] == "2027-01-01"
            assert data["confidence"]["batch_number"] == 0.98


@pytest.mark.asyncio
async def test_ml_extract_endpoint_empty_file_rejected():
    """Test POST /extract with empty file returns 400 Bad Request."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/extract",
            files={"file": ("empty.jpg", b"", "image/jpeg")},
        )
        assert response.status_code == 400
        assert "empty" in response.json()["detail"].lower()
