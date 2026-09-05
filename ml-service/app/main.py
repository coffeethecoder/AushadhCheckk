"""ML service entrypoint for AushadhCheck.

Exposes OCR extraction and pipeline endpoints.
This service assists extraction and matching only. No output from it may reach
a verdict field (Invariant I1), and anomaly endpoints return observations with
confidence scores, never a counterfeit determination (Invariant I5).

The OCR engine is loaded lazily on first use rather than at import: the model
weights are large, and a service that cannot answer /health until they load
looks dead to every orchestrator and healthcheck.
"""

import logging
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, UploadFile

from app.routers import ocr

logger = logging.getLogger("aushadhcheck.ml")

app = FastAPI(
    title="AushadhCheck ML",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# Mount OCR Router (exposes POST /extract)
app.include_router(ocr.router)

# Populated on first OCR call. None until then.
_engine: Any = None
_engine_error: str | None = None


def _get_extractor() -> Any:
    """Resolve the OCR entry point once, on first use.

    Importing pulls RapidOCR, spaCy and scispaCy plus their model weights —
    seconds to minutes, and several GB. Doing it at module scope would mean
    /health does not answer until it finishes, which reads as "dead" to every
    healthcheck and orchestrator.

    Import failures are captured rather than raised so /health keeps answering
    and the caller gets a clear 503 instead of a crashed process.
    """
    global _engine, _engine_error

    if _engine is not None:
        return _engine
    if _engine_error is not None:
        raise RuntimeError(_engine_error)

    try:
        # Through engine_select, not straight to one engine. `/ml/ocr` — which is
        # the endpoint the backend's scan path actually calls — resolved
        # `extract_medicine_info` directly, so setting OCR_ENGINE changed
        # `/extract` and silently did nothing here. A scan came back in 1.2s
        # with the regex reading while /ready reported "hybrid".
        from app.ocr.engine_select import extract

        _engine = extract
        return _engine
    except Exception as exc:
        _engine_error = f"{type(exc).__name__}: {exc}"
        logger.exception("ocr.engine_load_failed")
        raise RuntimeError(_engine_error) from exc


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe. Answers before the models are loaded, by design."""
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, Any]:
    """Readiness: whether the OCR engine can actually load.

    Separate from /health so a container is not killed while several GB of
    weights are still loading.
    """
    from app.ocr.engine_select import effective_engine, selected_engine

    # Both, because they can differ: `hybrid` degrades to `regex` wherever torch
    # is absent. Reporting only the configured name is how a service ends up
    # claiming an LLM pipeline it is not running.
    engines = {"engine": effective_engine(), "engineRequested": selected_engine()}

    try:
        _get_extractor()
        return {"status": "ready", "ocr": True, **engines}
    except RuntimeError as exc:
        return {"status": "degraded", "ocr": False, "reason": str(exc), **engines}


@app.post("/ml/ocr")
async def ocr_endpoint(images: Annotated[list[UploadFile], File()]) -> dict[str, Any]:
    """Read medicine packaging and return the fields found.

    **Invariant I4**: the caller shows these to the user for confirmation and
    verifies against the confirmed values, never against this output directly.

    **Invariant I1**: nothing returned here is a verdict, or an input to one.

    Bytes arriving here have already been validated, re-encoded and stripped of
    EXIF by the backend (§3.4) — this service never sees a raw client upload.
    """
    if not images:
        raise HTTPException(status_code=422, detail="No image supplied.")

    try:
        extract = _get_extractor()
    except RuntimeError as exc:
        # 503 rather than 500: the request was well-formed, the reader is not
        # available. The backend turns this into "try manual entry".
        raise HTTPException(status_code=503, detail=f"OCR engine unavailable. {exc}") from exc

    payload = await images[0].read()

    try:
        result = extract(payload)
    except Exception as exc:
        # Never echo the exception text to the caller — it can carry file paths.
        logger.exception("ocr.extract_failed")
        raise HTTPException(
            status_code=422, detail="That image could not be read. Try another photo."
        ) from exc

    confidence = result.get("confidence") or {}
    return {
        "batchNumber": result.get("batch_number"),
        "drugName": result.get("drug_name"),
        # The engine calls this `mfg_name`; the API contract calls it
        # `manufacturer`. Translate here rather than leaking the internal name.
        "manufacturer": result.get("mfg_name"),
        "mfgDate": result.get("mfg_date"),
        "expDate": result.get("exp_date"),
        # Computed from a stated shelf life ("best before 18 months from
        # manufacture") when the strip prints no expiry of its own. Deliberately
        # NOT merged into expDate: that field means "the date printed on this
        # strip", the packaging check is worded "Printed expiry date has not
        # passed", and Invariant I4 has the user confirm what was READ. A caller
        # showing this must say where it came from — `expDateBasis` is the
        # sentence to show.
        "expDateDerived": result.get("exp_date_derived"),
        "expDateBasis": result.get("exp_date_basis"),
        # Per-field 0-1. The UI marks low-confidence fields and focuses them
        # first, so this is load-bearing rather than decorative. Renamed to
        # match the field names the contract uses.
        "confidence": {
            "batchNumber": confidence.get("batch_number", 0.0),
            "drugName": confidence.get("drug_name", 0.0),
            "manufacturer": confidence.get("mfg_name", 0.0),
            "mfgDate": confidence.get("mfg_date", 0.0),
            "expDate": confidence.get("exp_date", 0.0),
        },
        # The engine does not report bounding boxes for final fields yet, so
        # there is nothing to localise. The contract allows omitting this, and
        # the UI degrades to fields-only rather than showing invented regions.
        "regions": {},
        "rawText": result.get("raw_text") or [],
        # Packaging MEASUREMENTS for Zone 4 — numbers, never conclusions. The
        # backend applies the thresholds and writes every word the user reads,
        # so a tampered payload cannot mint a clean packaging panel.
        "packagingEvidence": result.get("packaging_evidence"),
    }
