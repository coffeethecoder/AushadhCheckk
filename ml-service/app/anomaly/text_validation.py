"""Print-alignment MEASUREMENTS from OCR line geometry.

**This module reports numbers, not conclusions.** It returns the spread of text
baseline angles and how many lines it measured. Whether that spread means
anything — the thresholds, the wording, the confidence — is decided by the
backend, which owns every label the user reads.

That split is deliberate. The measurements travel back through the client
between the photo step and the verify step, and a client that could round-trip a
finished "consistent" verdict could mint a clean packaging panel for a strip it
never photographed. Numbers alone cannot do that: the backend applies its own
thresholds to whatever arrives, so the worst a tampered payload achieves is a
reading the backend then judges for itself.

WHY SPREAD AND NOT ANGLE
A photograph taken at an angle skews every line on the strip equally, so
absolute skew measures how the phone was held. Genuine printing gives
consistency — lines sharing a baseline direction — so the signal is how much the
angles disagree with each other.
"""

import math
import statistics
from typing import Any

# Below this, there is nothing meaningful to compare and two lines will agree or
# disagree by accident.
MIN_LINES = 4

# A line shorter than this fraction of the widest is usually a fragment, and its
# angle is dominated by measurement error rather than by the printing.
MIN_RELATIVE_WIDTH = 0.25


def _baseline_angle(box: Any) -> float | None:
    """Angle of one OCR quad's baseline in degrees, or None if unusable.

    Uses the bottom edge — the baseline of the text — rather than a diagonal,
    which would change with glyph height.
    """
    try:
        (x0, y0), (x1, y1) = box[3], box[2]  # bottom-left, bottom-right
    except (TypeError, IndexError, ValueError):
        return None
    dx, dy = float(x1) - float(x0), float(y1) - float(y0)
    if abs(dx) < 1e-6:
        return None
    return math.degrees(math.atan2(dy, dx))


def measure_alignment(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure baseline consistency across the label's text lines.

    `lines` is what `field_extraction._group_into_lines` produces: dicts with
    `blocks` (each carrying a `box`) and `span_width`.

    Returns `{"skewSpreadDegrees": float | None, "linesMeasured": int}`.
    `None` means "not measurable", which the backend renders as not assessed —
    never as a problem.
    """
    angles: list[float] = []
    widest = max((line.get("span_width") or 0) for line in lines) if lines else 0

    for line in lines:
        width = line.get("span_width") or 0
        if widest and width < widest * MIN_RELATIVE_WIDTH:
            continue
        for block in line.get("blocks") or []:
            angle = _baseline_angle(block.get("box"))
            if angle is not None:
                angles.append(angle)
            break  # one angle per line: the first block sets the baseline

    if len(angles) < MIN_LINES:
        return {"skewSpreadDegrees": None, "linesMeasured": len(angles)}

    return {
        "skewSpreadDegrees": round(statistics.pstdev(angles), 2),
        "linesMeasured": len(angles),
    }
