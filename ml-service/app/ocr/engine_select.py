"""Which extraction engine reads a photo, and what happens when it cannot.

Two engines produce the same field dict from the same image bytes:

    regex   app/ocr/field_extraction.py  RapidOCR, then patterns and heuristics
    llm     app/vlm/imgvlm.py            RapidOCR, then a local Qwen2.5-0.5B
                                          structures the text lines
    hybrid  app/ocr/hybrid.py            regex for every field, with the LLM
                                          allowed to improve drug_name only

Note what they share: **both read the image with RapidOCR**. The second is not a
vision model — Qwen2.5-0.5B-Instruct is text-only and never receives pixels, it
only reshapes the lines RapidOCR already produced. So OCR quality bounds both,
and an LLM cannot recover a character the reader got wrong.

WHY A SWITCH RATHER THAN A REPLACEMENT

`regex` is measured: 76.7% over the 12-photo baseline, batch_number 10/12 with
one wrong. `llm` is not measured yet. Swapping the request path to an unmeasured
engine is the move this project has repeatedly declined to make — the drug-name
dictionary, the image quality gates and five of seven contrast techniques were
all built, measured, and dropped on the evidence.

WHY THE IMPORT IS LAZY

`imgvlm` imports torch and transformers. Neither is in requirements-deploy.txt,
because nothing on the request path imported them and together they add roughly
4 GB to an image that has to build on a free container host. A module-level
import here would make the deployed ml-service fail to start. Importing inside
the call means the deployed service keeps working on `regex`, and `llm` is
available wherever those packages are installed.
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger("aushadhcheck.ml.engine")

REGEX = "regex"
LLM = "llm"
HYBRID = "hybrid"
_VALID = frozenset({REGEX, LLM, HYBRID})

# The measured engine is the default. Set OCR_ENGINE=llm to use the other one.
DEFAULT_ENGINE = REGEX


def selected_engine() -> str:
    """The engine named by OCR_ENGINE, or the measured default."""
    choice = os.environ.get("OCR_ENGINE", DEFAULT_ENGINE).strip().lower()
    if choice not in _VALID:
        logger.warning(
            "OCR_ENGINE=%r is not one of %s — falling back to %s",
            choice,
            sorted(_VALID),
            DEFAULT_ENGINE,
        )
        return DEFAULT_ENGINE
    return choice


def extract(image_bytes: bytes, engine: str | None = None) -> dict[str, Any]:
    """Read a photo with the selected engine.

    Falls back to `regex` if `llm` is selected but its dependencies are absent,
    rather than failing the request: a missing package is a deployment problem,
    and the user is still owed a reading of their medicine strip.
    """
    choice = engine or selected_engine()

    if choice == HYBRID:
        # Handles its own fallback to regex internally.
        from app.ocr.hybrid import extract_hybrid

        return extract_hybrid(image_bytes)

    if choice == LLM:
        try:
            from app.vlm.imgvlm import extract_medicine_info_vlm

            return extract_medicine_info_vlm(image_bytes)
        except ImportError as exc:
            # torch/transformers not installed — the deployed image on purpose.
            logger.warning(
                "OCR_ENGINE=llm requested but its dependencies are missing (%s); "
                "using %s instead",
                exc,
                REGEX,
            )

    from app.ocr.field_extraction import extract_medicine_info

    return extract_medicine_info(image_bytes)
