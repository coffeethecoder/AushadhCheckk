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

from rapidfuzz import fuzz, process
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache, version_key
from app.core.normalization import (
    normalize_drug_name,
    normalize_manufacturer_name,
    parse_date_flexible,
)
from app.repositories.alert_repo import AlertRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.verification import (
    PackagingAnalysis,
    PackagingCheck,
    PackagingEvidence,
)

# Cheap ceiling on how much label text we will scan. OCR on a busy strip can
# return a lot of lines, and every check below is linear over them.
MAX_LINES = 80
MAX_LINE = 300

# Fuzzy-match thresholds for the medicine-name check, on rapidfuzz's 0-100
# scale. Above EXACT_ENOUGH the name is the same product with different
# punctuation or a missing "IP". Between the two it is a near miss worth
# showing. Below NEAR_MISS we say nothing: the registry covers only tested
# medicines, so a low score means "not in our data", not "wrong".
EXACT_ENOUGH = 92.0
NEAR_MISS = 78.0

# Degrees of baseline disagreement across the label's text lines before we say
# anything. Set wide on purpose, and the width is measured: our five sample
# photos — hand-held, curved blister foil, ordinary lighting — spread by 1.0,
# 1.95, 1.98, 3.27 and 3.5 degrees. A tolerance of 8 leaves better than double
# the headroom over the worst of them, because a false alarm on a genuine strip
# costs a pharmacist's trust for a check that is not worth it.
SKEW_SPREAD_TOLERANCE = 8.0

# Match strength required before the logo counts as confirmed.
#
# An earlier version of this file argued that no threshold was needed — that
# the ML service's own keypoint floor was discriminator enough, since matching
# our five sample strips against crops taken FROM THOSE SAME PHOTOS produced a
# ratio for every self-pair and none for any cross-pair. That measurement was
# far too easy: it compared identical pixels.
#
# Repeating it against twenty-eight real manufacturer logos gave the opposite
# answer. Unrelated brands reach 0.04 to 0.075, and on a genuine Abbott product
# with abbott.png present the CORRECT reference scored 0.065 — behind an
# unrelated company at 0.075. The keypoint floor lets all of that through, so
# without a threshold every scan produced a confident match to a random brand.
#
# 0.20 sits comfortably above that noise, which means nothing currently clears
# it. That is the intended state: the references are website artwork while the
# strips are phone photos of ink on curved foil, and the check abstains until
# the crops are photographed from real packs.
LOGO_MATCH_CONSISTENT = 0.20

# There is still no `outside_tolerance` branch, and that has not changed:
# confirming a logo needs only a good match, but calling one WRONG would need a
# validation set of genuine strips shot in bad conditions. Guessing that
# threshold would fire on glare and accuse a named manufacturer. Confirmed or
# not confirmed, nothing in between.
#
# Confidence, when a match does clear the bar, stays low throughout — one weak
# signal from a phone photo against a small reference set.
LOGO_CONFIDENCE_FLOOR = 0.35
LOGO_CONFIDENCE_CEILING = 0.7

# Text that ought to appear somewhere on Indian retail packaging. Absence is
# reported as an observation, NOT as a defect: OCR routinely misses small print,
# and a partial photo of a strip legitimately will not contain it.
EXPECTED_MARKERS = {
    "batch_marker": (
        r"\bB\.?\s*(?:NO|No|no)\b|\bBATCH\b|\bLOT\b",
        "Batch number label",
    ),
    "expiry_marker": (r"\bEXP\b|\bEXPIRY\b|\bUSE\s*BEFORE\b", "Expiry date label"),
    "mfg_marker": (r"\bMFG\b|\bMFD\b|\bMANUFACTUR", "Manufacturing date label"),
    "licence_marker": (
        r"\bMFG\.?\s*LIC|\bLIC\.?\s*NO|\bM\.?L\.?\s*NO",
        "Manufacturing licence",
    ),
}


# A despaced comparison will match any long-enough fragment of a longer name,
# so short reads are held to word matching alone. Ten characters is past the
# point where a fragment could be a plausible whole medicine name.
MIN_DESPACED_QUERY = 10


def _name_similarity(query: str, candidate: str, **_: object) -> float:
    """How closely an OCR'd medicine name resembles a registry name, 0-100.

    Two scorers, because OCR fails these names in two different ways.

    `token_set_ratio` handles reordering and extra qualifiers — a strip printed
    "Metronidazole 400mg Tablets" against a registry entry reading
    "Metronidazole Tablets IP 400mg".

    The despaced comparison handles the failure this data actually produces:
    the reader runs words together. A real scan returned "METRONIDAZOLETABLETS"
    for "Metronidazole Tablets IP 400mg", which token matching scores at 80 —
    inside the near-miss band, so a genuine strip was told its spelling looked
    wrong. Removing spaces from both sides scores it 100. An invented name
    ("Zzzqqx Compound") still scores under 30 either way.
    """
    token_score = float(fuzz.token_set_ratio(query, candidate))

    flat_query = query.replace(" ", "")
    if len(flat_query) < MIN_DESPACED_QUERY:
        return token_score
    return max(
        token_score, float(fuzz.partial_ratio(flat_query, candidate.replace(" ", "")))
    )


def _clean(lines: list[str] | None) -> list[str]:
    """Bound and normalise untrusted OCR text before any check reads it."""
    if not lines:
        return []
    return [
        line.strip()[:MAX_LINE] for line in lines[:MAX_LINES] if line and line.strip()
    ]


class PackagingService:
    """Deterministic label checks for one scanned strip."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.alerts = AlertRepository(session)
        self.medicines = MedicineRepository(session)
        self.sources = SourceRepository(session)

    async def analyse(
        self,
        *,
        raw_text: list[str] | None,
        batch_number: str | None,
        drug_name: str | None = None,
        manufacturer: str | None = None,
        mfg_date: str | None = None,
        exp_date: str | None = None,
        evidence: "PackagingEvidence | None" = None,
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
            await self._drug_name_spelling(drug_name),
            self._print_alignment(evidence),
            self._logo_geometry(evidence),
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
                note_key="datesUnreadable",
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
                note_key="expiryNotAfterMfg",
                note_params={"exp": exp.isoformat(), "mfg": mfg.isoformat()},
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
                note_key="expiryUnreadable",
            )
        today: date = datetime.now(UTC).date()
        if exp < today:
            return PackagingCheck(
                id="expiry_passed",
                label="Printed expiry date has not passed",
                outcome="outside_tolerance",
                confidence=0.9,
                note=f"The printed expiry was {exp.isoformat()}. Speak to your pharmacist.",
                note_key="expiryPassed",
                note_params={"date": exp.isoformat()},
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
                note_key="noBatch",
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
            note_key="batchNotOnLabel",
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
                note_key="noManufacturer",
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
                note_key="manufacturerAbsent",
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
            note_key=None if on_label else "manufacturerNotOnLabel",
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
                        None
                        if found
                        else "Not found in the text read — often just unclear print."
                    ),
                    note_key=None if found else "markerNotFound",
                )
            )
        return results

    @staticmethod
    def _logo_geometry(evidence: PackagingEvidence | None) -> PackagingCheck:
        """Whether the manufacturer logo matches a reference crop we hold.

        The measurement comes from ORB feature matching in the ML service, which
        already resolves which reference to compare against — it has the OCR's
        manufacturer guess and the crops. The thresholds and the wording are
        here, so a client cannot round-trip a finished "logo verified" row (see
        `PackagingEvidence`).

        Two outcomes only, `consistent` or `not_assessed`. See the note on
        LOGO_CONFIDENCE_FLOOR for why there is no failing branch: with no
        reference for this maker, a photo too poor to match, or a match too
        weak to separate from coincidence, the honest answer is that we could
        not compare — not that the strip is wrong. We
        hold crops for a handful of manufacturers out of thousands, and absence
        is a fact about our collection, not about the medicine in someone's hand.
        """
        label = "Manufacturer logo matches our reference image"

        if evidence is None or evidence.logo_match_ratio is None:
            held = evidence.references_available if evidence else 0
            return PackagingCheck(
                id="logo_geometry",
                label=label,
                outcome="not_assessed",
                confidence=None,
                note=(
                    "The logo could not be matched to any reference image we hold. "
                    "We have references for only a few manufacturers, and glare or a "
                    "curved strip defeats the comparison as well."
                    if held
                    else "No reference logos are loaded, so the logo was not compared."
                ),
                note_key="logoNotCompared" if held else "logoNoReferencesLoaded",
            )

        # Above the noise floor, and measured rather than chosen. Matching each
        # sample strip against all 28 reference logos, WRONG brands scored 0.04
        # to 0.075 — and on a genuine Abbott product the correct reference came
        # SECOND at 0.065, behind an unrelated company at 0.075. Right and wrong
        # are not separable at that scale.
        #
        # The references are website artwork; the strips are phone photos of ink
        # on curved foil. Until the crops are photographed from real packs, no
        # threshold can tell a match from a coincidence, so the check abstains
        # rather than confirming something it cannot see. A blank row is honest;
        # "logo verified" against a number indistinguishable from noise is not.
        if evidence.logo_match_ratio < LOGO_MATCH_CONSISTENT:
            return PackagingCheck(
                id="logo_geometry",
                label=label,
                outcome="not_assessed",
                confidence=None,
                note=(
                    "The logo was compared against our reference image, but the result "
                    "was too weak to rely on. Glare and curved foil do this."
                ),
                note_key="logoTooWeak",
            )

        # Confidence rises with the ratio but stays low throughout: one weak
        # signal, from a phone photo, against a reference set of a handful.
        confidence = round(
            min(
                LOGO_CONFIDENCE_CEILING,
                LOGO_CONFIDENCE_FLOOR + evidence.logo_match_ratio,
            ),
            2,
        )
        brand = evidence.logo_brand
        return PackagingCheck(
            id="logo_geometry",
            label=label,
            outcome="consistent",
            confidence=confidence,
            note=(f"Matched our reference image for {brand}." if brand else None),
            note_key="logoMatched" if brand else None,
            note_params={"brand": brand} if brand else None,
        )

    async def _drug_name_spelling(self, drug_name: str | None) -> PackagingCheck:
        """Whether the medicine name resembles one CDSCO has written about.

        The misspelling check the work breakdown asks for. Counterfeits often
        carry near-miss brand names, so a name that *nearly* matches a real one
        is worth surfacing — but only as an observation.

        A NON-match is `not_assessed`, never a warning. The registry holds only
        medicines that have had a sample tested; the great majority of genuine
        products are simply absent, and flagging them would make the check
        useless noise. Same reasoning as `manufacturer_known`.
        """
        cleaned = normalize_drug_name(drug_name or "")
        if not cleaned:
            return PackagingCheck(
                id="drug_name_known",
                label="Medicine name matches one CDSCO has published about",
                outcome="not_assessed",
                confidence=None,
                note="No medicine name to compare.",
                note_key="noDrugName",
            )

        vocabulary = await self._drug_vocabulary()
        if not vocabulary:
            return PackagingCheck(
                id="drug_name_known",
                label="Medicine name matches one CDSCO has published about",
                outcome="not_assessed",
                confidence=None,
                note="The registry holds no medicine names to compare against.",
                note_key="drugVocabularyEmpty",
            )

        # The processor normalises the CANDIDATES as well as the query, which is
        # the point: rapidfuzz compares case-sensitively, and registry names are
        # stored as CDSCO wrote them, so without this an exact match scores as a
        # near miss and the user is told their spelling looks wrong. The
        # unmodified name survives in `best[0]` for the note.
        best = process.extractOne(
            cleaned,
            vocabulary,
            scorer=_name_similarity,
            processor=normalize_drug_name,
        )
        score = 0.0 if best is None else float(best[1])

        if score >= EXACT_ENOUGH:
            return PackagingCheck(
                id="drug_name_known",
                label="Medicine name matches one CDSCO has published about",
                outcome="consistent",
                confidence=round(score / 100, 2),
                note=None,
            )

        if score >= NEAR_MISS:
            # Close but not equal. Stated as what it is — a near match — with
            # the likeliest cause named first, because OCR misreads far more
            # often than anyone encounters a counterfeit.
            return PackagingCheck(
                id="drug_name_known",
                label="Medicine name matches one CDSCO has published about",
                outcome="outside_tolerance",
                confidence=round(score / 100, 2),
                note=(
                    f'Closest published name is "{best[0]}". Usually an OCR misread — '
                    "check the spelling on the strip against the packet."
                ),
                note_key="drugNearMiss",
                note_params={"closest": str(best[0])},
            )

        return PackagingCheck(
            id="drug_name_known",
            label="Medicine name matches one CDSCO has published about",
            outcome="not_assessed",
            confidence=None,
            note=(
                "This medicine is not in the published alert data. Most are not — "
                "CDSCO lists only those whose samples have been tested."
            ),
            note_key="drugAbsent",
        )

    async def _drug_vocabulary(self) -> list[str]:
        """Registry medicine names, cached against the ingest stamp.

        ~4,900 strings. They change only on ingest, so the key carries the last
        ingest timestamp and a new ingest simply produces a new key — the same
        invalidation-free pattern the State B aggregations use.
        """
        key = version_key("drugvocab", await self.sources.latest_ingested_at())
        cached = await cache.get_json(key)
        if isinstance(cached, list):
            return cached

        names = await self.medicines.all_brand_names()
        await cache.set_json(key, names)
        return names

    @staticmethod
    def _print_alignment(evidence: "PackagingEvidence | None") -> PackagingCheck:
        """Whether the label's text lines share a consistent baseline.

        The wording, the threshold and the confidence are all decided HERE, from
        a measurement ml-service took. That is what stops a tampered payload
        producing a clean panel: the client can send a number, but it cannot
        send a verdict.

        Absent or unmeasurable evidence is `not_assessed` — a photo too blurred
        or too partial to read is not a photo of a suspicious strip.
        """
        label = "Printed text lines share a consistent baseline"

        if evidence is None or evidence.skew_spread_degrees is None:
            return PackagingCheck(
                id="print_alignment",
                label=label,
                outcome="not_assessed",
                confidence=None,
                note="Too few clear lines of text were read to compare alignment.",
                note_key="alignmentTooFewLines",
            )

        spread = evidence.skew_spread_degrees
        if spread > SKEW_SPREAD_TOLERANCE:
            return PackagingCheck(
                id="print_alignment",
                label=label,
                outcome="outside_tolerance",
                confidence=0.5,
                note=(
                    f"Text lines vary in angle by about {spread:.0f} degrees. Curved or "
                    "creased packaging does this too — worth looking at the strip itself."
                ),
                note_key="alignmentSpread",
                note_params={"degrees": f"{spread:.0f}"},
            )

        # Confidence rises as the spread falls, capped well short of certainty:
        # one weak signal read off a phone photo.
        confidence = round(
            max(0.4, min(0.75, 1.0 - (spread / SKEW_SPREAD_TOLERANCE))), 2
        )
        return PackagingCheck(
            id="print_alignment",
            label=label,
            outcome="consistent",
            confidence=confidence,
            note=None,
        )
