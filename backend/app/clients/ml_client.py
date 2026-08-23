"""HTTP client for the ml-service (CLAUDE.md §3.4, Invariant I1).

The ML service assists *extraction* only. Nothing it returns reaches a verdict
field — the caller hands its output to the user for confirmation (Invariant I4)
and verifies against confirmed text, never against machine-read text.

Every call carries a hard timeout: the pipeline is expensive and a crafted image
must not be able to pin a worker indefinitely.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger("aushadhcheck.ml")


class MLServiceUnavailableError(Exception):
    """The ML service could not be reached or did not answer in time."""


@dataclass
class ExtractedFields:
    """What OCR read from a strip, before any human confirmation.

    Every field is optional: OCR failing to find a batch number is an ordinary
    outcome, not an error. `confidence` is per field because P6 marks the weak
    ones and focuses them first.
    """

    batch_number: str | None = None
    drug_name: str | None = None
    manufacturer: str | None = None
    mfg_date: str | None = None
    exp_date: str | None = None
    confidence: dict[str, float] = field(default_factory=dict)
    regions: dict[str, dict[str, float]] = field(default_factory=dict)


class MLClient:
    """Talks to the ml-service over HTTP."""

    def __init__(
        self, base_url: str | None = None, timeout: float | None = None
    ) -> None:
        self.base_url = (base_url or settings.ML_SERVICE_URL).rstrip("/")
        self.timeout = timeout or settings.ML_SERVICE_TIMEOUT_SECONDS

    async def is_available(self) -> bool:
        """Cheap liveness probe, used to give a useful message rather than a 500."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(f"{self.base_url}/health")
                return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def extract_fields(
        self, images: list[tuple[str, bytes, str]]
    ) -> ExtractedFields:
        """Run OCR over one or two strip photos.

        `images` is a list of (filename, content, content_type) — already
        sanitised by `core.upload`, so what leaves this process is our own
        re-encoded JPEG, never the bytes the client sent.
        """
        files = [
            ("images", (name, content, content_type))
            for name, content, content_type in images
        ]

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/ml/ocr", files=files)
                response.raise_for_status()
                payload: dict[str, Any] = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("ml.timeout after %ss", self.timeout)
            raise MLServiceUnavailableError(
                "The reader took too long. Try again."
            ) from exc
        except httpx.HTTPError as exc:
            # Log the failure class only — never the image or the response body.
            logger.warning("ml.unreachable: %s", type(exc).__name__)
            raise MLServiceUnavailableError(
                "The reader is unavailable right now."
            ) from exc

        return ExtractedFields(
            batch_number=payload.get("batchNumber") or payload.get("batch_number"),
            drug_name=payload.get("drugName") or payload.get("drug_name"),
            manufacturer=payload.get("manufacturer"),
            mfg_date=payload.get("mfgDate") or payload.get("mfg_date"),
            exp_date=payload.get("expDate") or payload.get("exp_date"),
            confidence=payload.get("confidence") or {},
            regions=payload.get("regions") or {},
        )


ml_client = MLClient()
