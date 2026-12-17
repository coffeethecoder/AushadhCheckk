"""A slow read must not freeze the service, pile up, or run past its deadline.

Regression: OCR ran synchronously inside an async handler, so /health hung for
the whole read and queued reads kept running after the backend gave up.
"""

import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient

import app.main as ml


@pytest.mark.asyncio
async def test_slow_read_keeps_health_up_rejects_second_and_times_out(monkeypatch):
    def slow_extract(_payload: bytes) -> dict:
        time.sleep(1.5)
        return {"batch_number": "X1"}

    monkeypatch.setattr(ml, "_get_extractor", lambda: slow_extract)
    monkeypatch.setattr(ml, "OCR_TIMEOUT_SECONDS", 0.5)
    files = {"images": ("strip-0.jpg", b"fake", "image/jpeg")}

    async with AsyncClient(transport=ASGITransport(app=ml.app), base_url="http://t") as client:
        first = asyncio.create_task(client.post("/ml/ocr", files=files))
        await asyncio.sleep(0.2)  # first read is now running on its thread

        started = time.perf_counter()
        health = await client.get("/health")
        assert health.status_code == 200
        assert time.perf_counter() - started < 0.3  # event loop not blocked

        busy = await client.post("/ml/ocr", files=files)
        assert busy.status_code == 503  # rejected, not queued

        assert (await first).status_code == 504  # deadline enforced

        # Timed out, but the thread is still reading: the slot stays taken.
        assert (await client.post("/ml/ocr", files=files)).status_code == 503
        await asyncio.sleep(1.2)  # thread finishes, slot frees
        assert ml._ocr_slot.locked() is False


@pytest.mark.asyncio
async def test_ocr_refuses_calls_without_the_backend_token(monkeypatch):
    """The service is public on Render; unauthenticated callers could skip the
    backend's upload checks and hold the one OCR slot."""
    monkeypatch.setattr(ml, "ML_SERVICE_TOKEN", "s3cret")
    monkeypatch.setattr(ml, "_get_extractor", lambda: lambda _b: {"batch_number": "X1"})
    files = {"images": ("strip-0.jpg", b"fake", "image/jpeg")}
    async with AsyncClient(transport=ASGITransport(app=ml.app), base_url="http://t") as client:
        assert (await client.post("/ml/ocr", files=files)).status_code == 401
        wrong = {"X-ML-Token": "nope"}
        assert (await client.post("/ml/ocr", files=files, headers=wrong)).status_code == 401
        ok = await client.post("/ml/ocr", files=files, headers={"X-ML-Token": "s3cret"})
        assert ok.status_code == 200
        assert (await client.get("/health")).status_code == 200  # probes stay open
