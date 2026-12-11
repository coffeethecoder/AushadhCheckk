"""Which extraction engine reads a photo, and what happens when it cannot.

Two engines produce the same field dict from the same image bytes:

    ocr-rules   app/ocr/field_extraction.py  RapidOCR, then patterns/heuristics
    ocr-llm     app/ocr/llm.py            RapidOCR, then a local Qwen2.5-0.5B
                                              structures the text lines
    ocr-hybrid  app/ocr/hybrid.py            RapidOCR, then rules for every
                                              field with the LLM allowed to
                                              improve drug_name only

    Every one of them starts with RapidOCR. The old names (regex/llm/hybrid)
    still work as aliases.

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

`app/ocr/llm.py` imports torch and transformers. Neither is in requirements-deploy.txt,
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

# Every engine reads the image with RapidOCR. The name says so, because
# "regex" alone read as an alternative TO ocr rather than what follows it —
# a misreading worth preventing in a room where someone may ask.
REGEX = "ocr-rules"
LLM = "ocr-llm"
HYBRID = "ocr-hybrid"
_VALID = frozenset({REGEX, LLM, HYBRID})

# The names these replaced. Accepted so an already-running service, a shell
# with the old value exported, or a teammate's notes keep working.
_ALIASES = {"regex": REGEX, "llm": LLM, "hybrid": HYBRID}

# `hybrid` is both the most accurate measured configuration (80.0% against
# regex's 76.7%) and safe to default to: where torch is absent — the deployed
# image, deliberately — it degrades to `regex` rather than failing.
#
# That graceful degradation is exactly why `effective_engine()` exists below. A
# default that silently becomes something else is only honest if the service
# will tell you what it actually resolved to.
DEFAULT_ENGINE = HYBRID


def selected_engine() -> str:
    """The engine named by OCR_ENGINE, or the measured default."""
    choice = os.environ.get("OCR_ENGINE", DEFAULT_ENGINE).strip().lower()
    choice = _ALIASES.get(choice, choice)
    if choice not in _VALID:
        logger.warning(
            "OCR_ENGINE=%r is not one of %s — falling back to %s",
            choice,
            sorted(_VALID),
            DEFAULT_ENGINE,
        )
        return DEFAULT_ENGINE
    return choice


def llm_available() -> bool:
    """Whether the LLM engine's dependencies can actually be imported.

    Checked rather than assumed: `requirements-deploy.txt` excludes torch and
    transformers on purpose, so a deployed instance configured for `hybrid` runs
    `regex`. Reporting the configured name in that case is how you end up
    demonstrating a pipeline that is not running.
    """
    from importlib.util import find_spec

    try:
        return find_spec("torch") is not None and find_spec("transformers") is not None
    except (ImportError, ValueError):
        return False


def effective_engine() -> str:
    """What will actually run, as opposed to what was asked for."""
    choice = selected_engine()
    if choice in (LLM, HYBRID) and not llm_available():
        return REGEX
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
            from app.ocr.llm import extract_medicine_info_vlm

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
