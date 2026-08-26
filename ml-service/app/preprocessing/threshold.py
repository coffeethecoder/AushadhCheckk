"""Contrast enhancement for text the reader cannot see at all.

Aimed at one specific, common failure: dark print on silver blister foil, and
print sitting under glare. Both leave text that is plainly legible to a person
and invisible to the detector, so no amount of parsing downstream can help —
the boxes are never produced.

WHY BLACKHAT
A morphological blackhat is the difference between a closed image and the image
itself, which is to say: the dark detail smaller than the structuring element.
That is exactly what printing on foil is — thin dark strokes over a bright,
uneven, specular background. Subtracting the background removes the glare
gradient along with it, which is why this works where contrast stretching does
not: CLAHE brightens the foil as enthusiastically as the ink.

MEASURED, NOT ASSUMED
Every technique here was tried against the sample photos through
scripts/ocr_accuracy.py before being kept, and most were discarded:

    technique            recovered
    baseline             nothing on either foil strip
    CLAHE                nothing
    unsharp mask         nothing
    adaptive threshold   nothing
    bilateral + CLAHE    nothing
    upscale 2-4x         med5 "ELIWEL"
    blackhat             med5 "ELIWEL", med7 "11/2023"

med7's manufacturing date is the interesting one: it is under a fold and a
highlight, and blackhat is the ONLY thing tested that recovered it.

Two of the failures resisted everything — med4's brand and both foil
manufacturers. Those are not contrast problems and are not pretended to be.
"""

from typing import Any

# Bigger than a stroke, smaller than the lighting variation. At 15px on these
# photos the kernel spans a character but not a word, so the background it
# removes is the foil rather than the text.
BLACKHAT_KERNEL = 15

# Small print is the other half of the problem: the detector needs pixels, and
# these photos are 500-900px wide. Cubic rather than nearest, because the edges
# matter more than the speed here — this only runs on a retry.
UPSCALE_FACTOR = 3.0


def emphasise_low_contrast_text(image: Any) -> Any:
    """Lift dark print off a bright, uneven background.

    Returns a 3-channel image so it can be handed straight back to the reader,
    which expects colour input. Returns the original unchanged on any failure —
    an enhancement that raises must not cost the caller its scan.
    """
    try:
        import cv2
    except ImportError:
        return image

    if image is None:
        return image

    try:
        grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (BLACKHAT_KERNEL, BLACKHAT_KERNEL)
        )
        lifted = cv2.morphologyEx(grey, cv2.MORPH_BLACKHAT, kernel)
        return cv2.cvtColor(lifted, cv2.COLOR_GRAY2BGR)
    except Exception:
        return image


def upscale(image: Any, factor: float = UPSCALE_FACTOR) -> Any:
    """Enlarge the image so small print has pixels to be detected in."""
    try:
        import cv2
    except ImportError:
        return image

    if image is None:
        return image

    try:
        return cv2.resize(
            image, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC
        )
    except Exception:
        return image
