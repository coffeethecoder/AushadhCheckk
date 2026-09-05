"""Each field read by whichever engine measurably wins it.

MEASURED, over the 12-photo baseline in scripts/ocr_accuracy.py:

    field           regex              llm                winner
    batch_number    10 ok,  1 wrong    4 ok,  7 wrong     regex, decisively
    mfg_date        10 ok,  0 wrong    3 ok,  3 wrong     regex, decisively
    exp_date         8 ok,  0 wrong    5 ok,  2 wrong     regex, decisively
    manufacturer     6 ok,  2 wrong    4 ok,  8 wrong     regex
    drug_name        4 ok,  5 wrong    7 ok,  5 wrong     llm
    overall         76.7%              46.7%

So the split is not a compromise, it is what the numbers say. The LLM is better
at brand names — layout varies and patterns do not generalise — and much worse
at everything else, because a 0.5B model asked to structure noisy OCR text fills
gaps by inventing plausible values.

WHAT THE LLM IS NOT ALLOWED TO TOUCH

`batch_number`, `mfg_date` and `exp_date` come from the regex engine and are
never overwritten. A wrong batch number is the one error that resolves to
someone else's recall — it produces a confident, specific, wrong verdict rather
than a blank. Seven wrong out of twelve is not a risk worth taking for a nicer
drug name. This is enforced structurally below, not by convention.

ONE OCR PASS

Both engines run RapidOCR internally, so calling them in sequence would read the
image twice — and OCR is the slow part. The regex engine already returns its
`raw_text` lines, and the LLM's `_llm_parse_json` consumes lines rather than
pixels, so the same read feeds both.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger("aushadhcheck.ml.hybrid")

# Fields the LLM may contribute. Everything else is the regex engine's, always.
#
# `drug_name` is the only measured win. `generic_name` and `composition` ride
# along because the regex engine does not attempt them at all, so anything the
# LLM offers is strictly more than nothing — and neither reaches a verdict.
LLM_OWNED = ("drug_name", "generic_name", "composition")

# Never overwritten, whatever the LLM returns. Listed explicitly so a future
# edit to LLM_OWNED cannot quietly hand one of these over.
REGEX_ONLY = ("batch_number", "mfg_date", "exp_date", "manufacturer", "mfg_name")


# Capital I read where a lowercase l belongs — the single most common OCR
# confusion on printed pharmaceutical text, because the glyphs are nearly
# identical in the condensed faces used on cartons.
#
# Only salt suffixes are corrected, and only as whole words. "HCI" is not a
# chemical that exists; "HCl" (hydrochloride) is on an enormous share of Indian
# formulations. The same holds for the others listed. Anything broader — a
# general I→l substitution — would corrupt genuine names, so this stays a short
# explicit list rather than a clever rule.
_OCR_SALT_FIXES = (
    (re.compile(r"\bHCI\b"), "HCl"),
    (re.compile(r"\bHCL\b"), "HCl"),
    (re.compile(r"\bNaCI\b", re.IGNORECASE), "NaCl"),
    (re.compile(r"\bKCI\b"), "KCl"),
)


def normalise_salts(value: str) -> str:
    """Repair salt suffixes an OCR pass reliably mangles.

    Measured: this alone turns "Vildagliptinand Metformin HCI Tablets" into a
    match for "Vildagliptin and Metformin HCl Tablets". The grader already
    ignores word spacing, so that one letter was the whole difference.
    """
    for pattern, replacement in _OCR_SALT_FIXES:
        value = pattern.sub(replacement, value)
    return value


def _is_empty(value: Any) -> bool:
    """Whether a field is worth replacing."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict)):
        return len(value) == 0
    return False


def extract_hybrid(image_bytes: bytes) -> dict[str, Any]:
    """Read with the regex engine, then let the LLM improve only its own fields.

    Falls back to the plain regex result whenever the LLM is unavailable or
    fails — a missing package or a model error must not cost the user the
    reading of their medicine strip.
    """
    from app.ocr.field_extraction import extract_medicine_info

    result = extract_medicine_info(image_bytes)

    lines = result.get("raw_text") or []
    if not lines:
        return result

    try:
        from app.vlm.imgvlm import _engine

        llm_fields = _engine._llm_parse_json(list(lines))
    except ImportError as exc:
        logger.warning("hybrid: LLM unavailable (%s) — returning regex result", exc)
        return result
    except Exception as exc:
        logger.warning("hybrid: LLM pass failed (%s) — returning regex result", exc)
        return result

    if not isinstance(llm_fields, dict):
        logger.warning("hybrid: LLM returned %s, not a dict", type(llm_fields).__name__)
        return result

    for field in LLM_OWNED:
        if field in REGEX_ONLY:  # defensive: the two lists must never overlap
            continue
        candidate = llm_fields.get(field)
        if _is_empty(candidate):
            continue
        # Only fill what regex left empty OR the one field the LLM measurably
        # wins. Letting it overwrite a populated drug_name is the whole point;
        # letting it overwrite anything else is not.
        if field == "drug_name" or _is_empty(result.get(field)):
            if isinstance(candidate, str):
                candidate = normalise_salts(candidate)
            result[field] = candidate

    return result
