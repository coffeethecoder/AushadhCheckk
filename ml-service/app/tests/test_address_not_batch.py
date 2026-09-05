"""A postal address must never be read as a batch number.

med4's batch panel is not in frame — ground truth is correctly null for all
three of batch, mfg and exp. The reader returned "RIDWAR-249403", assembled
from the OCR fragments 'idwar' (Haridwar) and '249403.U' (the PIN code, plus
the start of Uttarakhand).

That is the worst failure this reader has. Not a blank, which the user simply
fills in, and not obvious garble, which they would correct — a plausible batch
number invented from an address on a photo containing no batch at all. It then
gets looked up, and can resolve to a real recall for a different medicine.

The two thresholds in the rule were measured against every batch number in the
registry rather than chosen by eye. Those measurements are asserted here so a
future loosening has to argue with the data.
"""

from __future__ import annotations

from app.ocr.field_extraction import MedicineOCREngine

RULE = MedicineOCREngine._ADDRESS_PIN_SHAPE


def test_rejects_a_town_joined_to_a_pin_code():
    for address in ("RIDWAR-249403", "HARIDWAR 249403", "BADDI-173205", "SOLAN, 173205"):
        assert RULE.match(address), f"{address} should be rejected as an address"


def test_keeps_real_batch_numbers_from_the_registry():
    """Every one of these is a real batch number from the CDSCO registry.

    Zero false rejections across all 6,365 was the acceptance bar for this rule.
    """
    for batch in (
        "PGT241013",
        "516-013",
        "AM825005",
        "7250536",
        "L09-2402",
        "CC-190002",
        "K1224079",
        "MVO-070",
        "RSR-2602",
        "5D36",
        "VR061",
    ):
        assert not RULE.match(batch), f"{batch} is a real batch number and must survive"


def test_three_letter_prefixes_survive():
    """194 real batches match at >=3 letters — that threshold was too greedy."""
    for batch in ("ABC240032", "ADT251795", "AFL241415", "AGC240040"):
        assert not RULE.match(batch)


def test_prefixes_without_a_separator_survive():
    """Requiring a separator is what keeps these two, which >=5 alone rejected."""
    for batch in ("BILLF210125", "BREMD210001"):
        assert not RULE.match(batch)


def test_four_letter_prefixes_with_a_separator_survive():
    """These are real, and are why the letter threshold is 5 rather than 4."""
    for batch in ("DEML-304269", "GLEP-181006", "GLEP-181020"):
        assert not RULE.match(batch)


def test_a_pin_cannot_start_with_zero_or_nine():
    """Indian PIN codes run 1-8 in the first digit; those are not PIN-shaped."""
    assert not RULE.match("HARIDWAR-049403")
    assert not RULE.match("HARIDWAR-949403")
