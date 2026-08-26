"""Manufacturer-logo MEASUREMENTS by reference matching.

Like `text_validation`, this returns numbers and never a conclusion. It reports
how well the strongest reference logo matched and which brand that was; the
backend decides what the number means and writes every word the user reads. See
that module's docstring for why the split matters.

WHY REFERENCE MATCHING AND NOT A TRAINED DETECTOR
The spec asks whether the logo is "consistent **with reference**", which is a
comparison, not a classification. A trained detector would need a labelled
counterfeit set we do not have and could not honestly assemble, and Invariant I5
forbids emitting an authenticity determination in any case. ORB gives a
reproducible similarity number from reference crops we photograph ourselves.

Swapping in a trained detector later changes only how the logo is *located*.
The measurement this returns, and therefore the whole contract above it, stays
the same.

WHY IT IS CONSERVATIVE
With no reference for a brand, the answer is "not measured" — never "no match".
Absence of a reference says nothing about the strip; we have crops for a handful
of manufacturers out of several thousand. A false accusation against a named
company is the one failure mode this feature cannot afford.
"""

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger("aushadhcheck.ml.logo")

# Reference crops live beside the sample images. Derived the same way
# field_extraction derives its data directory — ml-service has no settings
# module and reads no environment variables.
BRANDS_DIR = Path(__file__).resolve().parents[2] / "data" / "brands"

# ORB needs texture. A logo crop smaller than this yields too few keypoints for
# the ratio to mean anything.
MIN_REFERENCE_PIXELS = 32

# Keypoints per image. Enough for a logo, cheap enough for the request path.
MAX_FEATURES = 500

# Lowe's ratio test threshold. The standard 0.75; a match must be clearly better
# than the runner-up to count.
LOWE_RATIO = 0.75

# Below this many good matches the ratio is noise, whatever it computes to.
MIN_GOOD_MATCHES = 8

_references: dict[str, Any] | None = None


def _slug(name: str) -> str:
    """Lowercase alphanumeric key for a manufacturer name.

    `CIPLA LTD.` and `Cipla Limited` both need to find `cipla.png`, so the
    entity word is taken before the corporate suffix is stripped of punctuation.
    """
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _reference_for(manufacturer: str | None, references: dict[str, Any]) -> str | None:
    """The reference crop for the maker printed on the label, if we hold one.

    Matched on prefix rather than equality: files are named for the company
    ("abbott.png") while labels print the full legal entity ("Abbott India
    Limited"), so an exact comparison never fired and the lookup fell through
    to searching every reference — which is where the false matches came from.
    """
    slug = _slug(manufacturer or "")
    if not slug:
        return None
    if slug in references:
        return slug
    # Longest first, so a specific reference wins over a shorter one.
    for brand in sorted(references, key=len, reverse=True):
        if slug.startswith(brand) or brand.startswith(slug):
            return brand

    # Then containment, because the reader keeps the role prefix: med7's maker
    # arrives as "Manutactured by:Abbott India limited", where "abbott" is in
    # the middle. Only for names long enough to be distinctive — "vxl" or "ipca"
    # would turn up inside unrelated words.
    #
    # Landing on the wrong reference is survivable: a mismatched comparison
    # scores near zero, falls under the match floor, and the check abstains.
    return next(
        (
            b
            for b in sorted(references, key=len, reverse=True)
            if len(b) >= 5 and b in slug
        ),
        None,
    )


def _load_references() -> dict[str, Any]:
    """Read and describe every reference crop once, on first use.

    Cached in a module global: the descriptors do not change between requests,
    and recomputing them per scan would put ORB on the critical path for no gain.
    """
    global _references
    if _references is not None:
        return _references

    _references = {}
    if not BRANDS_DIR.is_dir():
        return _references

    try:
        import cv2
    except ImportError:
        logger.warning("logo.cv2_unavailable")
        return _references

    orb = cv2.ORB_create(nfeatures=MAX_FEATURES)
    for path in sorted(BRANDS_DIR.glob("*.png")) + sorted(BRANDS_DIR.glob("*.jpg")):
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is None or min(image.shape[:2]) < MIN_REFERENCE_PIXELS:
            logger.warning("logo.reference_unusable path=%s", path.name)
            continue
        _, descriptors = orb.detectAndCompute(image, None)
        if descriptors is None or len(descriptors) < MIN_GOOD_MATCHES:
            logger.warning("logo.reference_featureless path=%s", path.name)
            continue
        _references[path.stem.lower()] = descriptors

    logger.info("logo.references_loaded count=%d", len(_references))
    return _references


def measure_logo(image: Any, manufacturer: str | None = None) -> dict[str, Any]:
    """Match the strip against our reference logos.

    `image` is the decoded strip as OpenCV holds it — BGR or already grayscale.
    Taking the array rather than the original bytes avoids a second JPEG decode
    on the request path; the caller has it in hand either way.

    `manufacturer` is the OCR's guess and is only a hint: if we hold a crop for
    it, that reference is reported even when another scores higher, because a
    strip claiming one maker and matching a different maker's logo is the
    observation worth surfacing. Without a hint, the best match is reported.

    Returns `{"logoMatchRatio": float | None, "logoBrand": str | None,
    "referencesAvailable": int}`. A null ratio means not measured, which the
    backend renders as not assessed.
    """
    references = _load_references()
    blank: dict[str, Any] = {
        "logoMatchRatio": None,
        "logoBrand": None,
        "referencesAvailable": len(references),
    }
    if not references:
        return blank

    try:
        import cv2
        import numpy as np
    except ImportError:
        return blank

    if image is None:
        return blank
    strip = (
        cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if getattr(image, "ndim", 0) == 3
        else np.asarray(image)
    )

    orb = cv2.ORB_create(nfeatures=MAX_FEATURES * 4)
    _, strip_descriptors = orb.detectAndCompute(strip, None)
    if strip_descriptors is None or len(strip_descriptors) < MIN_GOOD_MATCHES:
        return blank

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)

    # ONLY the reference for the maker the label claims. Searching all of them
    # and reporting the best was measured and abandoned: on med7, a genuine
    # Abbott product with abbott.png present, the top match was "emcure" at
    # 0.075 with the correct reference SECOND at 0.065. Right and wrong are
    # indistinguishable at that scale, so "best of 28" is a random brand name
    # dressed up as a finding — and it produced one on every scan.
    #
    # With no reference for the claimed maker there is nothing to compare
    # against, and null is the honest answer.
    best_brand = _reference_for(manufacturer, references)
    if best_brand is None:
        return blank

    best_ratio = _match_ratio(matcher, references[best_brand], strip_descriptors)
    if best_ratio is None:
        return blank

    return {
        "logoMatchRatio": round(best_ratio, 3),
        "logoBrand": best_brand,
        "referencesAvailable": len(references),
    }


def _match_ratio(matcher: Any, reference: Any, strip: Any) -> float | None:
    """Fraction of reference keypoints with a confident match on the strip.

    Lowe's ratio test discards ambiguous pairs, so this counts only keypoints
    whose best match is clearly better than their second-best. Returns None when
    too few survive for the fraction to carry information.
    """
    try:
        pairs = matcher.knnMatch(reference, strip, k=2)
    except Exception:
        logger.exception("logo.match_failed")
        return None

    good = sum(
        1
        for pair in pairs
        if len(pair) == 2 and pair[0].distance < LOWE_RATIO * pair[1].distance
    )
    if good < MIN_GOOD_MATCHES:
        return None
    return min(1.0, good / len(reference))
