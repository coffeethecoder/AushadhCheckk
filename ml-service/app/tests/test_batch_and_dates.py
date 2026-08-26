"""Batch-number and date extraction from label text.

The theme running through every test here is that ABSTAINING IS A PASS.

A batch number is the one field the whole product turns on: it is looked up
against the CDSCO registry, and a wrong one resolves to a real published alert
for a real batch of somebody else's medicine. Being told nothing was found
costs the user a manual entry. Being told the wrong thing costs them the answer.

So each of these cases is a place where a slightly greedier regex would have
produced something confident and wrong, and the assertion is that it does not.
"""

import pytest

from app.ocr.field_extraction import MedicineOCREngine


@pytest.fixture(scope="module")
def engine() -> MedicineOCREngine:
    """The singleton engine. Constructing it loads OCR weights once."""
    return MedicineOCREngine()


def lines(*texts: str) -> list[dict[str, str]]:
    """Label text in the shape `_extract_batch_and_dates` consumes."""
    return [{"text": t} for t in texts]


# ---------------------------------------------------------------------------
# The value sits beside the key
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("B.No.AM825005 MAX.RETAIL PRICE", "AM825005"),
        ("B.No.FH-1145 M.R.P.Rs.177.00 PER 10 TABS.", "FH-1145"),
        ("Batch No: XYZ123", "XYZ123"),
        ("LOT 4471B", "4471B"),
    ],
)
def test_batch_beside_its_key(engine: MedicineOCREngine, text: str, expected: str):
    assert engine._extract_batch_and_dates(lines(text))[0] == expected


def test_an_address_never_becomes_a_batch_number(engine: MedicineOCREngine):
    """The value must be the NEXT token, not merely somewhere further along.

    "B.No. 12, Tuem Industrial Estate" has a two-character value — too short for
    the value pattern — so a loose search runs straight past it and returns
    "Industrial". Anchoring makes the short value fail outright instead.
    """
    assert engine._extract_batch_and_dates(lines("B.No. 12, Tuem Industrial Estate"))[0] is None


# ---------------------------------------------------------------------------
# A bare "No." — the key lost its "B"
# ---------------------------------------------------------------------------


def test_batch_printed_sideways_up_the_strip(engine: MedicineOCREngine):
    """Real read from the Sinarest sample, where the leading "B" was lost.

    The batch panel is printed rotated along the edge of the blister, and the
    first character is what the reader drops. Before this, med1's batch — the
    only field that matters for a lookup — was missed entirely.
    """
    text = "No.7250536 MFG DT.0CT.25"
    assert engine._extract_batch_and_dates(lines(text))[0] == "7250536"


@pytest.mark.parametrize(
    "text",
    [
        "Mfg Lic.No.:1014",
        "Fssai Lic.No.: 11514009000458",
        "Plot No. 34, Sector-8A",
        "Piot No.60,Tuemlndustrial Estate",
        "Please call Customer Care on Tel. No.: +91 (022) 6649 9100",
        "Customer Care No.: 1800-309-5608",
        "Regd. No. 12345678",
        "Sr.No.998877",
    ],
)
def test_other_numbers_introduced_by_no_are_not_batches(engine: MedicineOCREngine, text: str):
    """Indian labels are full of numbers announced exactly like a batch.

    Every string here appears on our own sample strips, and the Sinarest label
    alone carries three of them. Accepting a bare "No." without asking what
    kind of number it introduces would turn each into a confident wrong answer.

    Note "Piot No.60" — the reader's misspelling of "Plot". The word guard
    cannot catch that one, which is why length is a second, independent check.
    """
    assert engine._batch_from_bare_no(lines(text)) is None


# ---------------------------------------------------------------------------
# The key and its value are printed apart
# ---------------------------------------------------------------------------


def test_batch_found_when_the_code_is_printed_elsewhere(engine: MedicineOCREngine):
    """Pre-printed "B.No.#" with the code ink-jetted somewhere else.

    Scanning the whole label is only safe because the key proves a batch
    exists, and because the token must be something nothing else could be.
    """
    label = lines("B.No#", "Dettol Antiseptic Liquid", "9872J8", "MRP Rs.85")
    assert engine._extract_batch_and_dates(label)[0] == "9872J8"


def test_two_possible_codes_means_no_answer(engine: MedicineOCREngine):
    """The safeguard that matters most in the whole file.

    Choosing between two candidates is a coin toss over which medicine the user
    is told about. Neither is worth the risk, so neither is returned.
    """
    label = lines("B.No#", "Dettol Liquid", "9872J8", "7745K2")
    assert engine._extract_batch_and_dates(label)[0] is None


def test_no_batch_key_means_the_label_is_never_scanned(engine: MedicineOCREngine):
    """Without a key there is no evidence a batch is present at all.

    A batch-shaped token on a label that never mentions a batch is a licence
    number, a barcode fragment, or a pack code.
    """
    assert engine._extract_batch_and_dates(lines("Dettol Liquid", "9872J8"))[0] is None


@pytest.mark.parametrize("value", ["500 Tablets", "20", "2026"])
def test_short_or_labelled_numbers_are_not_batch_codes(engine: MedicineOCREngine, value: str):
    """Pack sizes and years look like batches to a lax pattern.

    A long plain number is NOT on this list, and cannot be: Sinarest's real
    batch is "7250536". Sitting directly under a batch key, a run of digits is
    indistinguishable from a genuine code, and refusing it would lose a real
    one to avoid a hypothetical.
    """
    assert engine._extract_batch_and_dates(lines("B.No#", value))[0] is None


# ---------------------------------------------------------------------------
# Expiry stated as a shelf life
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "mfg", "expected"),
    [
        ("Best Before 18 months from the date of mfg", "01/2026", "07/2027"),
        ("Expires 24 months from manufacture", "04/2025", "04/2027"),
        ("Use before 36 months from the date of manufacturing", "10/2025", "10/2028"),
        ("Best before 6 months", "12/2025", "06/2026"),
    ],
)
def test_expiry_computed_from_a_stated_shelf_life(
    engine: MedicineOCREngine, text: str, mfg: str, expected: str
):
    """Supplements and many OTC packs print no expiry, only a shelf life.

    The Tendoheal sample says "Best Before 18 months from the date of mfg" and
    nothing else, so there is no expiry to read — but there is one to work out.
    """
    derived, basis = engine._derive_expiry(lines(text), mfg)
    assert derived == expected
    assert "months" in basis


def test_a_computed_expiry_is_never_passed_off_as_a_printed_one(engine: MedicineOCREngine):
    """It comes back in its own field, and `exp_date` stays what was READ.

    Merging it would make three things untrue at once: `exp_date` would no
    longer mean "printed on this strip", Zone 4's row reading "Printed expiry
    date has not passed" would describe arithmetic, and Invariant I4 would have
    the user confirming a date that appears nowhere on their medicine.
    """
    label = lines("Best Before 18 months from the date of mfg")

    # The manufacturing date is passed in rather than extracted: conftest
    # replaces dateparser with a mock, so a date routed through the extractor
    # here would be a MagicMock rather than a month. What is under test is the
    # separation of the two fields, not date parsing.
    assert (
        engine._extract_batch_and_dates(label)[2] is None
    ), "nothing was printed, so nothing was read"

    derived, basis = engine._derive_expiry(label, "01/2026")
    assert derived == "07/2027"
    assert basis == "18 months from manufacture"


def test_no_manufacturing_date_means_nothing_to_count_from(engine: MedicineOCREngine):
    label = lines("Best Before 18 months from the date of mfg")
    assert engine._derive_expiry(label, None) == (None, None)


@pytest.mark.parametrize("text", ["Store below 30C", "Contains 18 tablets", "18 mg per dose"])
def test_unrelated_numbers_do_not_produce_an_expiry(engine: MedicineOCREngine, text: str):
    assert engine._derive_expiry(lines(text), "01/2026") == (None, None)


def test_an_absurd_shelf_life_is_ignored(engine: MedicineOCREngine):
    """A misread digit turning 18 into 180 months should not invent a 2041 expiry."""
    label = lines("Best Before 999 months from the date of mfg")
    assert engine._derive_expiry(label, "01/2026") == (None, None)
