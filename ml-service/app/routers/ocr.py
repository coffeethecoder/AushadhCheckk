"""OCR router for medicine packaging text and field extraction."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

logger = logging.getLogger("aushadhcheck_ml.ocr")

router = APIRouter(prefix="", tags=["ocr"])


class CompositionItem(BaseModel):
    """Extracted chemical entity item."""

    name: str
    strength: str | None = None
    confidence: float = 0.0
    source: str | None = None


class OCRExtractResponse(BaseModel):
    """Response payload for medicine field extraction."""

    drug_name: str | None = Field(default=None, description="Brand or formulation name")
    generic_name: str | None = Field(default=None, description="Generic/salt name")
    composition: list[CompositionItem] = Field(
        default_factory=list, description="Extracted active ingredients"
    )
    mfg_name: str | None = Field(default=None, description="Manufacturer company name")
    batch_number: str | None = Field(default=None, description="Batch number identifier")
    mfg_date: str | None = Field(default=None, description="Manufacturing date string")
    exp_date: str | None = Field(default=None, description="Expiry date string")
    confidence: dict[str, float] = Field(
        default_factory=dict, description="Field-level confidence scores (0.0 - 1.0)"
    )
    raw_text: list[str] = Field(
        default_factory=list, description="Raw OCR lines detected on package"
    )


@router.post(
    "/extract",
    response_model=OCRExtractResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract medicine fields from packaging image",
    description="Runs RapidOCR and NER/regex field extraction on an uploaded strip or box photo.",
)
async def extract_fields(
    file: Annotated[UploadFile, File(description="Image file (JPEG, PNG, WebP)")],
) -> dict[str, Any]:
    """Read image bytes and extract medicine metadata."""
    if not file or not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded",
        )

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    try:
        # Engine chosen by OCR_ENGINE (regex | llm). Imported lazily inside
        # engine_select so the deployed image, which carries neither torch nor
        # transformers, still starts. See app/ocr/engine_select.py.
        from app.ocr.engine_select import extract

        return extract(image_bytes)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("OCR field extraction failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OCR extraction engine failure: {exc}",
        ) from exc
