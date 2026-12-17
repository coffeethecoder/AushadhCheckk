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

    def __init__(
        self,
        message: str = "ML service is currently unreachable",
        status_code: int = 503,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


# Alias for backward compatibility
MLServiceClientError = MLServiceUnavailableError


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
    raw_text: list[str] = field(default_factory=list)
    # Packaging measurements from the label geometry. Numbers only — the
    # backend decides what they mean (app/services/packaging_service.py).
    packaging_evidence: dict[str, Any] | None = None


class MLClient:
    """Talks to the ml-service over HTTP."""

    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        self.base_url = (base_url or settings.ML_SERVICE_URL).rstrip("/")
        self.timeout = timeout or getattr(settings, "ML_SERVICE_TIMEOUT_SECONDS", 30.0)
        # Shared secret: the ml-service is publicly reachable on Render and
        # refuses OCR calls without it (see ml-service/app/main.py).
        self.headers = (
            {"X-ML-Token": settings.ML_SERVICE_TOKEN} if settings.ML_SERVICE_TOKEN else {}
        )

    async def is_available(self) -> bool:
        """Cheap liveness probe, used to give a useful message rather than a 500."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(f"{self.base_url}/health")
                return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def extract_fields(self, images: list[tuple[str, bytes, str]]) -> ExtractedFields:
        """Run OCR over one or two strip photos.

        `images` is a list of (filename, content, content_type) — already
        sanitised by `core.upload`, so what leaves this process is our own
        re-encoded JPEG, never the bytes the client sent.
        """
        files = [
            ("images", (name, content, content_type)) for name, content, content_type in images
        ]

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/ml/ocr", files=files, headers=self.headers
                )
                response.raise_for_status()
                payload: dict[str, Any] = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("ml.timeout after %ss", self.timeout)
            raise MLServiceUnavailableError(
                "The reader took too long. Try again.", status_code=504
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("ml.unreachable: %s", type(exc).__name__)
            raise MLServiceUnavailableError(
                "The reader is unavailable right now.", status_code=503
            ) from exc

        return ExtractedFields(
            batch_number=payload.get("batchNumber") or payload.get("batch_number"),
            drug_name=payload.get("drugName") or payload.get("drug_name"),
            manufacturer=payload.get("manufacturer") or payload.get("mfg_name"),
            mfg_date=payload.get("mfgDate") or payload.get("mfg_date"),
            exp_date=payload.get("expDate") or payload.get("exp_date"),
            confidence=payload.get("confidence") or {},
            regions=payload.get("regions") or {},
            raw_text=payload.get("raw_text") or payload.get("rawText") or [],
            packaging_evidence=payload.get("packagingEvidence")
            or payload.get("packaging_evidence"),
        )

    async def extract_medicine_info(
        self,
        image_bytes: bytes,
        filename: str = "image.jpg",
        content_type: str = "image/jpeg",
    ) -> dict[str, Any]:
        """Send single image bytes to ml-service /extract or /ml/ocr and return parsed OCR fields."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                files = {"file": (filename, image_bytes, content_type)}
                response = await client.post(
                    f"{self.base_url}/extract", files=files, headers=self.headers
                )

                if response.status_code == 404:
                    # Fallback to /ml/ocr
                    files_ocr = [("images", (filename, image_bytes, content_type))]
                    response = await client.post(
                        f"{self.base_url}/ml/ocr", files=files_ocr, headers=self.headers
                    )

                if response.status_code != 200:
                    logger.error(
                        "ML service returned error %d: %s",
                        response.status_code,
                        response.text,
                    )
                    raise MLServiceUnavailableError(
                        f"ML service error: {response.text}",
                        status_code=response.status_code,
                    )

                return response.json()
        except httpx.ConnectError as exc:
            logger.error("Failed to connect to ML service at %s: %s", self.base_url, exc)
            raise MLServiceUnavailableError(
                "ML service is currently unreachable",
                status_code=503,
            ) from exc
        except httpx.TimeoutException as exc:
            logger.error("ML service request timed out after %.1fs", self.timeout)
            raise MLServiceUnavailableError(
                "ML service extraction timed out",
                status_code=504,
            ) from exc
        except MLServiceUnavailableError:
            raise
        except Exception as exc:
            logger.error("Unexpected error in MLServiceClient: %s", exc, exc_info=True)
            raise MLServiceUnavailableError(
                f"ML client communication error: {exc}",
                status_code=502,
            ) from exc


# Alias for backward compatibility
MLServiceClient = MLClient
ml_client = MLClient()
