"""Packaging observations from label text (Zone 4, Invariant I5).

**These are observations, never a verdict.** Nothing here says "genuine",
"counterfeit", "pass" or "fail". Each check reports what was seen and how
confident we are that we saw it — a pharmacist judges what it means. We do not
have the labelled data to justify a counterfeit claim, and asserting one about a
named manufacturer is indefensible technically and legally.

**Invariant I1 holds strictly.** These run AFTER the verdict is decided by the
registry lookup and cannot influence it. In the response they are siblings of
`verdict`, never inputs to it.

WHY THIS LIVES IN THE BACKEND AND NOT ml-service
Every check here needs either the confirmed fields or the registry, both of
which are here, and none of them involve a model — they are date arithmetic and
string comparison. Putting them behind an HTTP hop would add latency and a
failure mode to a path with a two-second budget, for nothing. When the logo
geometry work lands it belongs in ml-service, and its observations merge into
this same list.

WHAT IS DELIBERATELY ABSENT
`model_accuracy` and `test_set_size` are null, because no model runs. The UI
quotes those numbers inline, so a fabricated figure would be quoted as fact.
"""

import re
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.normalization import normalize_manufacturer_name, parse_date_flexible
from app.repositories.alert_repo import AlertRepository
from app.schemas.verification import PackagingAnalysis, PackagingCheck

# Cheap ceiling on how much label text we will scan. OCR on a busy strip can
# return a lot of lines, and every check below is linear over them.
MAX_LINES = 80
MAX_LINE = 300

# Text that ought to appear somewhere on Indian retail packaging. Absence is
# reported as an observation, NOT as a defect: OCR routinely misses small print,
# and a partial photo of a strip legitimately will not contain it.
EXPECTED_MARKERS = {
    "batch_marker": (r"\bB\.?\s*(?:NO|No|no)\b|\bBATCH\b|\bLOT\b", "Batch number label"),
    "expiry_marker": (r"\bEXP\b|\bEXPIRY\b|\bUSE\s*BEFORE\b", "Expiry date label"),
    "mfg_marker": (r"\bMFG\b|\bMFD\b|\bMANUFACTUR", "Manufacturing date label"),
    "licence_marker": (r"\bMFG\.?\s*LIC|\bLIC\.?\s*NO|\bM\.?L\.?\s*NO", "Manufacturing licence"),
}


def _clean(lines: list[str] | None) -> list[str]:
    """Bound and normalise untrusted OCR text before any check reads it."""
    if not lines:
        return []
    return [line.strip()[:MAX_LINE] for line in lines[:MAX_LINES] if line and line.strip()]


class PackagingService:
    """Deterministic label checks for one scanned strip."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.alerts = AlertRepository(session)

    async def analyse(
        self,
        *,
        raw_text: list[str] | None,
        batch_number: str | None,
        manufacturer: str | None,
        mfg_date: str | None,
        exp_date: str | None,
    ) -> PackagingAnalysis | None:
        """Observations for a photographed strip, or None when there was no photo.

        Returning None rather than an empty analysis is deliberate: an empty
        panel would imply we examined the packaging and found nothing to say.
        """
        lines = _clean(raw_text)
        if not lines:
            return None

        haystack = " \n".join(lines).upper()

        checks: list[PackagingCheck] = [
            self._date_order(mfg_date, exp_date),
            self._already_expired(exp_date),
            self._batch_on_label(batch_number, haystack),
            await self._manufacturer_matches_registry(manufacturer, haystack),
        ]
        checks.extend(self._expected_markers(haystack))

        return PackagingAnalysis(
            checks=checks,
            # No model ran. See the module docstring.
            model_accuracy=None,
            test_set_size=None,
        )

    # ------------------------------------------------------------------
    # Individual observations
    # ------------------------------------------------------------------

    @staticmethod
    def _date_order(mfg_date: str | None, exp_date: str | None) -> PackagingCheck:
        """Expiry should be after manufacture.

        The strongest signal available without a model, and it needs no
        reference data: an expiry earlier than the manufacturing date cannot be
        right on any genuine strip. It is still reported as an observation —
        the likeliest cause is a misread digit, not a forgery.
        """
        mfg = parse_date_flexible(mfg_date or "")
        exp = parse_date_flexible(exp_date or "")
        if mfg is None or exp is None:
            return PackagingCheck(
                id="date_order",
                label="Expiry date falls after the manufacturing date",
                outcome="not_assessed",
                confidence=None,
                note="Both dates could not be read from the strip.",
            )
        if exp <= mfg:
            return PackagingCheck(
                id="date_order",
                label="Expiry date falls after the manufacturing date",
                outcome="outside_tolerance",
                confidence=0.95,
                note=(
                    f"The expiry ({exp.isoformat()}) is not after the manufacturing date "
                    f"({mfg.isoformat()}). This is often a misread digit — check the strip."
                ),
            )
        return PackagingCheck(
            id="date_order",
            label="Expiry date falls after the manufacturing date",
            outcome="consistent",
            confidence=0.95,
            note=None,
        )

    @staticmethod
    def _already_expired(exp_date: str | None) -> PackagingCheck:
        """Whether the printed expiry has already passed.

        Reported, not advised (Invariant I6). We state the date; what to do
        about the medicine is for a pharmacist to say.
        """
        exp = parse_date_flexible(exp_date or "")
        if exp is None:
            return PackagingCheck(
                id="expiry_passed",
                label="Printed expiry date has not passed",
                outcome="not_assessed",
                confidence=None,
                note="The expiry date could not be read from the strip.",
            )
        today: date = datetime.now(UTC).date()
        if exp < today:
            return PackagingCheck(
                id="expiry_passed",
                label="Printed expiry date has not passed",
                outcome="outside_tolerance",
                confidence=0.9,
                note=f"The printed expiry was {exp.isoformat()}. Speak to your pharmacist.",
            )
        return PackagingCheck(
            id="expiry_passed",
            label="Printed expiry date has not passed",
            outcome="consistent",
            confidence=0.9,
            note=None,
        )

    @staticmethod
    def _batch_on_label(batch_number: str | None, haystack: str) -> PackagingCheck:
        """Whether the confirmed batch number actually appears in the label text.

        Catches the case where a user corrected the batch number to something
        the strip does not show — a typo, or the wrong strip in frame. Compared
        with punctuation removed, because CDSCO and packaging both write batch
        numbers with inconsistent slashes and spacing.
        """
        if not batch_number:
            return PackagingCheck(
                id="batch_on_label",
                label="Batch number appears on the strip",
                outcome="not_assessed",
                confidence=None,
                note="No batch number to compare.",
            )
        key = re.sub(r"[^A-Z0-9]", "", batch_number.upper())
        flattened = re.sub(r"[^A-Z0-9]", "", haystack)
        if key and key in flattened:
            return PackagingCheck(
                id="batch_on_label",
                label="Batch number appears on the strip",
                outcome="consistent",
                confidence=0.85,
                note=None,
            )
        return PackagingCheck(
            id="batch_on_label",
            label="Batch number appears on the strip",
            outcome="outside_tolerance",
            confidence=0.6,
            note=(
                "The batch number checked was not found in the text read from the photo. "
                "That often means it was edited by hand, or the print is unclear."
            ),
        )

    async def _manufacturer_matches_registry(
        self, manufacturer: str | None, haystack: str
    ) -> PackagingCheck:
        """Whether the manufacturer on the label is one CDSCO has on record.

        A maker we cannot place is NOT reported as suspicious. CDSCO's list
        covers manufacturers that have had a sample tested, which is a small
        slice of the industry — most legitimate makers are simply absent. The
        observation is "we could not place this name", and that is all.
        """
        if not manufacturer:
            return PackagingCheck(
                id="manufacturer_known",
                label="Manufacturer name is one CDSCO has published about",
                outcome="not_assessed",
                confidence=None,
                note="No manufacturer name to compare.",
            )

        normalised = normalize_manufacturer_name(manufacturer)
        known = bool(normalised) and await self.alerts.manufacturer_is_known(normalised)

        if not known:
            return PackagingCheck(
                id="manufacturer_known",
                label="Manufacturer name is one CDSCO has published about",
                outcome="not_assessed",
                confidence=None,
                note=(
                    "This maker is not in the published alert data. Most manufacturers "
                    "are not — CDSCO lists only those whose samples have been tested."
                ),
            )

        # Known to the registry: does the printed text agree with the name we
        # were given? A mismatch here is worth surfacing.
        entity = re.sub(r"[^A-Z0-9]", "", manufacturer.split(",")[0].upper())[:18]
        flattened = re.sub(r"[^A-Z0-9]", "", haystack)
        on_label = bool(entity) and entity in flattened

        return PackagingCheck(
            id="manufacturer_known",
            label="Manufacturer name is one CDSCO has published about",
            outcome="consistent" if on_label else "outside_tolerance",
            confidence=0.75 if on_label else 0.55,
            note=(
                None
                if on_label
                else "The manufacturer checked was not found in the text read from the photo."
            ),
        )

    @staticmethod
    def _expected_markers(haystack: str) -> list[PackagingCheck]:
        """Whether standard label elements were found in the text.

        Absence is `not_assessed`, not a defect. OCR misses small print
        constantly, and a photo of one corner of a strip legitimately will not
        contain the licence number. Reporting a missing marker as a problem
        would generate false alarms on ordinary photographs.
        """
        results: list[PackagingCheck] = []
        for check_id, (pattern, label) in EXPECTED_MARKERS.items():
            found = re.search(pattern, haystack) is not None
            results.append(
                PackagingCheck(
                    id=check_id,
                    label=f"{label} found on the strip",
                    outcome="consistent" if found else "not_assessed",
                    confidence=0.7 if found else None,
                    note=(
                        None if found else "Not found in the text read — often just unclear print."
                    ),
                )
            )
        return results
