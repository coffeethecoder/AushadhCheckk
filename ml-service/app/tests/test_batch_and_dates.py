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


def test_a_computed_expiry_is_never_passed_off_as_a_printed_one(
    engine: MedicineOCREngine,
):
    """It comes back in its own field, and `exp_date` stays what was READ.

    Merging it would make three things untrue at once: `exp_date` would no
    longer mean "printed on this strip", Zone 4's row reading "Printed expiry
    date has not passed" would describe arithmetic, and Invariant I4 would have
    the user confirming a date that appears nowhere on their medicine.
    """
    label = lines("Best Before 18 months from the date of mfg")

    # The manufacturing date is passed in rather than extracted, so this test
    # covers the separation of the two fields and nothing else. Date parsing
    # has its own cases above.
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


# ---------------------------------------------------------------------------
# Rejoining a batch code the reader split
# ---------------------------------------------------------------------------


def test_a_genuinely_split_code_is_rejoined(engine: MedicineOCREngine):
    """The case the merge exists for: the reader boxed the code in two pieces.

    Extraction sees only "AM8250", which matches nothing in the registry.
    """
    label = lines("B.No AM8250", "AM825005")
    assert engine._merge_split_batch("AM8250", label) == "AM825005"


@pytest.mark.parametrize(
    "text",
    [
        "B.No FH-1145M.R.P.R",  # verbatim from med3 — no space at all
        "B.No.FH-1145 M.R.P.Rs.177.00 PER 10 TABS.",
        "B.No FH-1145MAX.RETAIL PRICE",
        "FH-1145MRP",
    ],
)
def test_price_text_running_into_the_code_is_not_part_of_it(engine: MedicineOCREngine, text: str):
    """Regression: med3 was read as "FH-1145M", the M opening "M.R.P.".

    Indian strips print the price hard against the batch and the reader
    reproduces that, so the naive continuation of a code is usually label text.
    An earlier merge kept its own list of trailing noise — it had MRP but not a
    bare M — and so re-attached the exact character the shared cleanup had just
    stripped. Candidates now go back through that same cleanup, so there is one
    definition of noise rather than two that drift.

    The cost of getting this wrong is not a cosmetic one: "FH-1145M" is looked
    up verbatim, finds nothing, and a recalled batch is reported as
    `not_in_registry` on a screen that looks no different.
    """
    assert engine._merge_split_batch("FH-1145", lines(text)) == "FH-1145"


def test_two_possible_continuations_means_no_merge(engine: MedicineOCREngine):
    """Same rule as the orphan search: a coin toss is not an answer.

    The truncated code at least fails honestly.
    """
    label = lines("B.No AM8250", "AM825005", "AM825099")
    assert engine._merge_split_batch("AM8250", label) == "AM8250"


def test_med3_batch_survives_the_whole_pipeline(engine: MedicineOCREngine):
    """End to end over the real line, since the unit above passed while this failed.

    The merge runs after extraction and can overwrite a value that was already
    correct, so the guarantee has to be asserted at the exit of the pipeline,
    not only at the function that broke it.
    """
    label = lines("B.No FH-1145M.R.P.R", "TENDOHEAL TABLETS")
    assert engine._extract_batch_and_dates(label)[0] == "FH-1145"


# ---------------------------------------------------------------------------
# Cases found by running all twelve sample photos
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The key carries its own "No.", which used to sit between key and value
        # and defeat the adjacency check.
        ("BATCH NO.516-013", "516-013"),
        ("Batch No:RSR-2602", "RSR-2602"),
        ("BATCH NUMBER 4471B", "4471B"),
    ],
)
def test_batch_keys_that_carry_their_own_number_word(
    engine: MedicineOCREngine, text: str, expected: str
):
    """Matching only "BATCH" left "NO." blocking the value.

    Both of these are real reads. med12 returned the drug STRENGTH
    ("50MG/500MG") as its batch number, and med10 returned "406Zee" — lifted
    out of the marketer's address, "Unit No. 406 Zee Nayak MG Road".
    """
    assert engine._extract_batch_and_dates(lines(text))[0] == expected


def test_a_batch_beginning_with_a_noise_word_survives(engine: MedicineOCREngine):
    """ "RS" inside "RSR-2602" was deleting the entire batch number.

    The noise pattern that strips trailing price text had no closing word
    boundary, so it matched two characters into a real code and cut from there.
    Any batch starting MAX/PER/EXP/MFG/TAB would have gone the same way.
    """
    assert engine._extract_batch_and_dates(lines("Batch No:RSR-2602"))[0] == "RSR-2602"


def test_price_still_stripped_when_run_into_the_code(engine: MedicineOCREngine):
    """The other half of that boundary change, which is easy to break.

    Noise words need a CLOSING boundary but must not require an opening one —
    strips print the price hard against the code with no gap to find.
    """
    assert engine._extract_batch_and_dates(lines("B.No.FH-1145MAX.RETAIL PRICE"))[0] == "FH-1145"


def test_a_four_character_batch_is_not_too_short(engine: MedicineOCREngine):
    """Dapaworth prints "No.5D36". A five-character floor threw it away."""
    assert engine._extract_batch_and_dates(lines("No.5D36 MFG 03/2025"))[0] == "5D36"


def test_a_bare_no_will_not_accept_a_run_of_letters(engine: MedicineOCREngine):
    """The Dettol bottle returned a batch number of "tforuseroudyese".

    Worse than the nonsense itself: it satisfied the batch field, so the search
    that would have found the real code never ran.
    """
    assert engine._batch_from_bare_no(lines("No.tforuseroudyese")) is None


def test_a_code_stamped_behind_a_marker_symbol(engine: MedicineOCREngine):
    """Bottles print a legend instead of values, then stamp the code.

    Dettol's label reads "For B. No.(#), MRP (Inclusive of all taxes), Mfg.
    Date ($) & Expiry Date (Y), see coding on pack" with "#VR061" printed
    below. The symbol is the label naming which token it means, so it outranks
    an unmarked one — without that the search abstains, because the same label
    also carries a toll-free number, a PWM registration and a licence number.
    """
    label = lines(
        "For B. No.(#), MRP (Inclusive of all taxes), see coding on pack",
        "#VR061 159.37",
        "Toll Free Number: 18001035012",
        "PWM Reg. No.: BO-27-000-06-AABCR2655Q-22",
    )
    assert engine._extract_batch_and_dates(label)[0] == "VR061"


def test_a_marked_code_still_has_to_look_like_one(engine: MedicineOCREngine):
    """The marker raises a candidate's rank; it does not excuse its shape.

    The stamps here are pure digits and pure letters, so neither can be told
    apart from a price or a word, and both are refused despite the marker.

    The product name sits between the key and the stamps deliberately: a
    candidate on the line directly beneath the key is judged by the adjacency
    rule, not this one, and would otherwise be accepted before the marked
    search ever ran.
    """
    label = lines("B.No#", "Dettol Antiseptic Liquid", "#12345", "#ABCDE")
    assert engine._extract_batch_and_dates(label)[0] is None


# ---------------------------------------------------------------------------
# Names: the manufacturer drives Zone 2, so a wrong one misattributes a record
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "Calclum Carbonate",  # lifted from a composition table (med8)
        "Dapaworth",  # the brand on the front of the strip (med11)
        "AWHO-GMPCertifed Co",  # a quality mark, misread (med10)
        "An ISO 9001 Certified Co.",
        "WHO-GMP Certified",
        "Mg",
    ],
)
def test_things_that_are_not_companies_are_rejected(engine: MedicineOCREngine, value: str):
    """Every string here was returned as a manufacturer by a real scan.

    The corporate-keyword test used to run on the source LINE, but cleaning
    strips role prefixes and stray words, so what reached the user was often a
    fragment with no company marker left in it. It is now checked on the value
    that actually leaves the function.

    Certification phrases need matching as substrings rather than whole words:
    the reader runs them together and misspells them, and "AWHO-GMPCertifed Co"
    ends in "Co", which satisfies the corporate test on its own.
    """
    assert not engine._is_company_name(value)


@pytest.mark.parametrize(
    "value",
    [
        "Centaur Pharmaceuticals Pvt. Ltd.",
        "JUPITERBIO LABS PVT . LTD",
        "LOTUS PHARMA CEUTICALS",
        "Abbott India Limited",
        "Signature Phytochemical Industries",
        "Reckitt Benckiser (India) Pvt. Ltd.",
    ],
)
def test_real_manufacturers_still_pass(engine: MedicineOCREngine, value: str):
    """The guard has to let genuine names through, spacing damage included."""
    assert engine._is_company_name(value)


def test_a_medicine_name_needs_a_vowel(engine: MedicineOCREngine):
    """med9 is a plain foil blister with a batch panel and no brand anywhere.

    It came back named "BME" — a fragment assembled from surrounding print.
    Inventing a product name for a strip that has none is worse than leaving
    the field blank, which Invariant I4 already asks the user to fill in.
    """
    assert engine._name_is_invalid("BME")
    assert engine._name_is_invalid("XYZ")


@pytest.mark.parametrize(
    "value",
    ["TENDOHEAL", "DIGENE", "Sinarest", "Glipvas Met", "Dapaworth", "Rosuvastatin"],
)
def test_real_medicine_names_are_not_rejected(engine: MedicineOCREngine, value: str):
    assert not engine._name_is_invalid(value)


# ---------------------------------------------------------------------------
# Dates: keys that carry their own "DATE", and legends
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected_mfg"),
    [
        ("MFG DATE12/2025", "12/2025"),
        ("MFG.DATE:12/2025", "12/2025"),
        ("Mfg. Date : 03/2026", "03/2026"),
        ("MFD.11/2023", "11/2023"),
    ],
)
def test_manufacturing_keys_that_carry_their_own_date_word(
    engine: MedicineOCREngine, text: str, expected_mfg: str
):
    """ "DATE" left between the key and the value swallowed the value.

    "MFG DATE12/2025" was read as the date "ATE12" — three letters and two
    digits, close enough in shape to "MAR-26" to reach the parser — and med12's
    manufacturing date was lost entirely.
    """
    assert engine._extract_batch_and_dates(lines(text))[1] == expected_mfg


def test_expiry_survives_the_reader_splitting_the_word(engine: MedicineOCREngine):
    """ "EXPIRY" comes back as "EXP IRY" often enough to be worth handling."""
    assert engine._extract_batch_and_dates(lines("EXP IRYDATE:11/2028"))[2] == "11/2028"


def test_dates_stamped_behind_symbols_are_ordered_not_decoded(
    engine: MedicineOCREngine,
):
    """The Dettol bottle prints a legend and stamps the values below it.

    Which symbol means which is never read from the legend — the reader mangles
    that line into "Date {$) &Exp iry Date]see coding on pack", and a symbol
    convention learned from one brand would not travel. The two dates are
    ordered instead: manufacture precedes expiry on every medicine ever made.
    """
    label = lines(
        "For B. No.(#), MRP (Inclusive of all taxes), Mfg. Date ($) & Expiry Date (Y)",
        "$03/26",
        "¥08/29",
    )
    _, mfg, exp = engine._extract_batch_and_dates(label)
    assert (mfg, exp) == ("03/2026", "08/2029")


def test_a_dilution_ratio_is_not_a_stamped_date(engine: MedicineOCREngine):
    """ "1 tablespoon in 250ml water (1:20)" reads back as "water(1.20)".

    That parses cleanly as January 2020. Accepting any punctuation as a marker
    let it in as a third candidate, which made the method abstain and cost the
    bottle both of its real dates. Markers are a small set of distinctive
    glyphs; brackets and full stops are not among them.
    """
    label = lines("1 tablespoon in 250ml water(1.20) for cleaning", "$03/26", "¥08/29")
    _, mfg, exp = engine._extract_batch_and_dates(label)
    assert (mfg, exp) == ("03/2026", "08/2029")


def test_stamped_dates_never_overwrite_a_labelled_one(engine: MedicineOCREngine):
    """A date read from a real MFG/EXP key always wins over an inferred pair."""
    label = lines("MFG DATE 01/2024", "EXP DATE 12/2027", "$03/26", "¥08/29")
    _, mfg, exp = engine._extract_batch_and_dates(label)
    assert (mfg, exp) == ("01/2024", "12/2027")


def test_one_stamped_date_alone_is_not_enough(engine: MedicineOCREngine):
    """With a single value there is nothing to order, so nothing is inferred."""
    assert engine._extract_batch_and_dates(lines("$03/26"))[1] is None


# ---------------------------------------------------------------------------
# Drug names: ranking against OCR fragments of the packaging artwork
# ---------------------------------------------------------------------------


def test_a_strength_is_not_a_medicine_name(engine: MedicineOCREngine):
    """med12 prints "50 mg / 500 mg" larger than the brand.

    Candidate score is driven by text height, so the strength outscored
    "GLIPVAS MET" six to one and won. The scorer's own unit pattern allowed
    only a single trailing unit, so a doubled one slipped past it.
    """
    assert engine._STRENGTH_ONLY.fullmatch("50MG/500MG")
    assert engine._STRENGTH_ONLY.fullmatch("10 MG")
    assert not engine._STRENGTH_ONLY.fullmatch("GLIPVASMET")


def test_run_together_label_words_are_still_excluded(engine: MedicineOCREngine):
    """ "INCL. OF ALL TAXES" comes back as "ALLTAXES".

    A leading word boundary cannot match inside it, so the fragment survived as
    a product-name candidate. Long, distinctive label words now need only a
    closing boundary — nothing is named after them.
    """
    assert engine._is_excluded("ALLTAXES")
    assert engine._is_excluded("INCLUSIVEOFALLTAXES")
    # Short ones keep both boundaries: a real brand may end in these letters.
    assert not engine._is_excluded("MARS")


@pytest.mark.parametrize(
    "text",
    [
        "DOSAGE: Strategic alliance with 10",
        "As directed by the Physician",
        "Keep out of reach",
    ],
)
def test_prose_is_not_a_product_name(engine: MedicineOCREngine, text: str):
    """A name is a name, not a sentence. med10 returned a fragment of one."""
    assert engine._PROSE_WORD.search(text)


def test_an_all_lowercase_run_is_a_fragment(engine: MedicineOCREngine):
    """ "natire", carved out of med12's Signature graphic, outscored the brand.

    Nothing on a strip is set in lowercase except body text, so an all-lowercase
    candidate is a piece of something else. Every real name in the sample set is
    capitals or title case.
    """
    candidate = {
        "cleaned_text": "natire",
        "height": 40.0,
        "width": 6,
        "y_top": 0,
        "word_count": 1,
        "conf": 1.0,
        "dict_score": 0.0,
        "prominence": 1.0,
        "raw_frequency": 1,
        "ner_score": 0.0,
        "exact_ner": False,
        "is_composition_text": False,
        "non_product_line": False,
        "near_corporate_context": False,
    }
    assert engine._name_candidate_score(candidate, 1000) == 0.0

    candidate["cleaned_text"] = "Sinarest"
    assert engine._name_candidate_score(candidate, 1000) > 0.0


def test_a_hyphenated_brand_is_not_a_label_value_pair(engine: MedicineOCREngine):
    """ "DICEGO-CALPLUS" was discarded as though it were "MFG:12".

    The label/value pattern accepted a LETTER after the separator, so any
    hyphenated brand matched it. A label pair has a number for its value.
    """
    assert not engine._name_is_invalid("DICEGO-CALPLUS")
    assert engine._LABEL_VALUE_RE.match("MFG:12")
    assert engine._LABEL_VALUE_RE.match("NO.516")
    assert not engine._LABEL_VALUE_RE.match("DICEGO-CALPLUS")


# ---------------------------------------------------------------------------
# Grouping OCR boxes into printed lines
# ---------------------------------------------------------------------------


def box(x, y, w, h):
    """An axis-aligned quad in the shape RapidOCR returns."""
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def test_sideways_text_is_recognised_by_its_shape(engine: MedicineOCREngine):
    """RapidOCR returns AXIS-ALIGNED boxes — the top edge always has dy of 0.

    So the quad carries no angle at all, and reading one off it reports
    "horizontal" for every block on the label. What survives is the shape:
    "EXP.FEB" printed sideways sits in a box 32 wide and 128 tall.
    """
    assert engine._is_vertical_text(box(0, 0, 32, 128), "EXP.FEB")
    assert not engine._is_vertical_text(box(0, 0, 200, 30), "METRONIDAZOLE")
    # A short string in a tall font is nearly square and must not count.
    assert not engine._is_vertical_text(box(0, 0, 17, 20), "60")


def test_a_sideways_panel_is_joined_into_one_line(engine: MedicineOCREngine):
    """The change that recovered med9's dates.

    The reader splits that strip's panel into neighbouring boxes — "MFD.MAR"
    and ".MAR.26" at 0.99 confidence each. Grouping purely by y_center assumes
    text runs across the image, so for a sideways panel every fragment landed on
    a line of its own, no line ever read "MFD.MAR.26", and both dates were lost
    on a strip the reader had in fact read perfectly.
    """
    blocks = [
        {
            "text": t,
            "box": box(100, y, 30, 110),
            "height": 24.0,
            "width": 110.0,
            "y_center": y + 55,
            "y_top": y,
            "x_left": 100,
            "x_center": 115,
            "x_min": 100,
            "y_min": y,
            "aabb_w": 30,
            "aabb_h": 110,
            "vertical": True,
            "conf": 0.99,
        }
        for t, y in (("MFD.MAR", 0), (".MAR.26", 115))
    ]
    lines = engine._group_into_lines(blocks)
    assert len(lines) == 1
    assert "MFD.MAR" in lines[0]["text"] and ".MAR.26" in lines[0]["text"]


def test_repeats_of_the_same_panel_stay_separate(engine: MedicineOCREngine):
    """Blister strips print the same panel several times down the foil.

    Sharing an axis is therefore not enough to be one line. Without a gap limit
    med9's three repeats merged into "B.NO 6C NO.6C10138 B.NO 6C1", where the
    key landed beside a fragment of the wrong repeat and the batch was lost.
    """
    blocks = [
        {
            "text": t,
            "box": box(100, y, 30, 110),
            "height": 24.0,
            "width": 110.0,
            "y_center": y + 55,
            "y_top": y,
            "x_left": 100,
            "x_center": 115,
            "x_min": 100,
            "y_min": y,
            "aabb_w": 30,
            "aabb_h": 110,
            "vertical": True,
            "conf": 0.99,
        }
        # Same column, but a long way apart — a second printing of the panel.
        for t, y in (("B.NO.6C10138", 0), ("B.NO.6C10138", 900))
    ]
    assert len(engine._group_into_lines(blocks)) == 2


def test_upright_text_still_groups_across_the_image(engine: MedicineOCREngine):
    """The ordinary case has to keep working."""
    blocks = [
        {
            "text": t,
            "box": box(x, 50, 90, 26),
            "height": 26.0,
            "width": 90.0,
            "y_center": 63,
            "y_top": 50,
            "x_left": x,
            "x_center": x + 45,
            "x_min": x,
            "y_min": 50,
            "aabb_w": 90,
            "aabb_h": 26,
            "vertical": False,
            "conf": 0.98,
        }
        for t, x in (("METRONIDAZOLE", 10), ("TABLETS", 105))
    ]
    lines = engine._group_into_lines(blocks)
    assert len(lines) == 1
    assert lines[0]["text"] == "METRONIDAZOLE TABLETS"


# ---------------------------------------------------------------------------
# Reading the label again sideways
# ---------------------------------------------------------------------------


def test_rotation_retry_only_runs_when_something_is_missing(engine: MedicineOCREngine):
    """A pass costs about 1.4s, so strips that read fully at 0 degrees pay nothing.

    Doing three orientations unconditionally would put every scan well past the
    budget for no gain on the majority of labels.
    """
    complete = {
        "batch_number": "AM825005",
        "mfg_date": "04/2025",
        "exp_date": "03/2029",
    }
    # A None image would raise if the retry actually tried to rotate it.
    assert engine._fill_from_rotations(None, dict(complete)) == complete


def test_a_rotated_pass_never_overwrites_what_was_already_read(
    engine: MedicineOCREngine,
):
    """Only empty fields are filled, so a second look can add but never replace.

    The upright read is the better evidence; the sideways pass exists to find
    panels the reader could not detect at all in the first orientation.
    """
    import numpy as np

    original = {
        "batch_number": "AM825005",
        "mfg_date": None,
        "exp_date": "03/2029",
        "confidence": {},
    }
    blank = np.zeros((40, 40, 3), dtype=np.uint8)
    filled = engine._fill_from_rotations(blank, dict(original))
    assert filled["batch_number"] == "AM825005"
    assert filled["exp_date"] == "03/2029"


def test_retry_passes_stop_when_the_next_would_overrun_the_time_budget(
    engine: MedicineOCREngine, monkeypatch: pytest.MonkeyPatch
):
    """On a slow host a hard photo used to time out with nothing; now it returns
    what it read and the user types the gap on the confirm screen.
    """
    import time

    import numpy as np

    import app.ocr.field_extraction as fe

    passes = []

    def fake_pass(_img, _allow_rotation=True):
        passes.append(1)
        time.sleep(0.05)
        return {"batch_number": None, "mfg_date": None, "exp_date": None}

    monkeypatch.setattr(engine, "process_image", fake_pass)
    blank = np.zeros((40, 40, 3), dtype=np.uint8)
    empty = {"batch_number": None, "mfg_date": None, "exp_date": "03/2029", "confidence": {}}

    # First pass took 0.3 s against a 0.5 s budget: a second would overrun.
    monkeypatch.setattr(fe, "OCR_TIME_BUDGET_SECONDS", 0.5)
    result = engine._fill_from_rotations(blank, dict(empty), time.monotonic() - 0.3)
    assert passes == []
    assert result["exp_date"] == "03/2029"  # what was read is kept

    # Ample budget: every retry runs, as before.
    monkeypatch.setattr(fe, "OCR_TIME_BUDGET_SECONDS", 60)
    engine._fill_from_rotations(blank, dict(empty), time.monotonic())
    assert len(passes) == len(engine._RETRY_PASSES)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("A0T-8001", "AOT-8001"),  # zero between letters is the letter O
        ("AM825005", "AM825005"),  # zeros between digits stay digits
        ("VR061", "VR061"),  # letter on one side, digit on the other: ambiguous
        ("6C10138", "6C10138"),
        ("516-013", "516-013"),
    ],
)
def test_zero_and_letter_o_are_corrected_only_when_unambiguous(
    engine: MedicineOCREngine, raw: str, expected: str
):
    """med8's batch came back as "A0T-8001" once rotation found it.

    Both neighbours must agree before a character changes. A batch number is
    looked up verbatim, so one wrong character reports a recalled batch as not
    being in the registry — but over-correcting would corrupt a genuine code,
    so the ambiguous cases are left exactly as read.
    """
    assert engine._clean_batch_val(raw) == expected


# ---------------------------------------------------------------------------
# Contrast enhancement for foil and glare
# ---------------------------------------------------------------------------


def test_enhancement_returns_an_image_the_reader_can_use():
    """Three channels out, because the reader expects colour input."""
    import numpy as np

    from app.preprocessing.threshold import emphasise_low_contrast_text, upscale

    photo = np.full((60, 90, 3), 200, dtype=np.uint8)
    photo[25:35, 20:70] = 40  # dark print on a bright background

    lifted = emphasise_low_contrast_text(photo)
    assert lifted.shape == photo.shape
    # Blackhat keeps the dark detail and discards the background, so the print
    # ends up BRIGHTER than the foil it sat on.
    assert lifted[30, 45].mean() > lifted[5, 5].mean()

    assert upscale(photo, 2.0).shape[:2] == (120, 180)


def test_enhancement_never_costs_the_caller_its_scan():
    """A retry is a bonus pass; if it fails the upright read still stands."""
    from app.preprocessing.threshold import emphasise_low_contrast_text, upscale

    assert emphasise_low_contrast_text(None) is None
    assert upscale(None) is None
    assert emphasise_low_contrast_text("not an image") == "not an image"


def test_a_misread_leading_letter_still_finds_the_date(engine: MedicineOCREngine):
    """Contrast enhancement made med7's date visible — as "YFD.11/2023".

    The value was perfect and the key had a Y where the M belongs. "FD" or "FG"
    followed by a date is distinctive enough to carry the match, and it is the
    leading character the reader loses.
    """
    assert engine._extract_batch_and_dates(lines("YFD.11/2023"))[1] == "11/2023"
    assert engine._extract_batch_and_dates(lines("MFD.11/2023"))[1] == "11/2023"


def test_the_relaxed_key_does_not_fire_mid_word(engine: MedicineOCREngine):
    """A word boundary keeps "?FD"/"?FG" from matching inside ordinary text."""
    assert engine._extract_batch_and_dates(lines("SOMEWORDOFD 11/2023"))[1] is None


# ---------------------------------------------------------------------------
# Registry vocabulary: manufacturers only
# ---------------------------------------------------------------------------


def test_run_together_corporate_suffixes_are_still_recognised(
    engine: MedicineOCREngine,
):
    """ "SIGNATURE PHYTOCHEMICAL INDUSTRIES" arrives with the last word glued on.

    A leading word boundary cannot match inside "PHYTOCHEMICALINDUSTRIES", so
    the real manufacturer was filtered out before it could be scored at all.
    Long suffixes now need only a closing boundary.
    """
    assert engine._is_company_name("SIGNATURE PHYTOCHEMICALINDUSTRIES")
    assert engine._is_company_name("LOTUS PHARMA CEUTICALS")
    assert engine._is_company_name("Abbott India Limited")
    # Short suffixes keep both boundaries: "CO" and "INC" sit inside ordinary
    # words far too often.
    assert not engine._is_company_name("CONCENTRATE")


def test_the_registry_boost_needs_a_near_whole_name_match(engine: MedicineOCREngine):
    """At looser thresholds the corporate suffix does all the work.

    "CALS LTD" — a fragment of a name a price sticker covers — scores 71
    against "CIPLA LTD" on the strength of "LTD" alone, while a correct "Abbott
    India limited" scores 23. Only a near-whole-name match carries information.
    """
    if not engine.mfg_dict:  # vocabulary not generated in this checkout
        pytest.skip("manufacturer_dictionary.txt is empty")

    assert engine._matches_known_manufacturer("MOREPEN LABORATORIES")
    assert engine._matches_known_manufacturer("SIGNATURE PHYTOCHEMICAL INDUSTRIES")
    assert not engine._matches_known_manufacturer("CALS LTD")
    assert not engine._matches_known_manufacturer("Dapaworth")


def test_the_drug_dictionary_is_deliberately_empty(engine: MedicineOCREngine):
    """One was built from the registry and thrown away — see the exporter.

    The registry lists products that FAILED quality testing, not Indian
    medicine brands. Measured on the sample photos it ranked garbage ABOVE every
    correct answer: "BATHING" scored 100 against "PERMITOP ANTISCABIES BATHING
    BAR" while "Sinarest" scored 15, because none of these brands have ever been
    recalled and ordinary words that are in the registry match OCR fragments
    perfectly.

    If someone repopulates this file, the harness will show it: drug_name fell
    from 4 correct to 3 and wrong rose from 5 to 6.
    """
    assert not engine.drug_dict


def test_a_read_name_is_never_replaced_by_a_dictionary_entry(engine: MedicineOCREngine):
    """Refinement ranks candidates; it must not substitute a different product.

    This used to snap the read text to its nearest registry entry at a
    similarity as low as 60 across six thousand names — a genuine "TENDOHEAL"
    came back as "ABLETS", and the Dettol bottle was renamed "PERMITOP
    ANTISCABIES BATHING BAR", a real product that was not in the photograph.

    Invariant I4 has the user confirm what was READ. A name they never saw on
    the strip is not something they can meaningfully check.

    Note the result may still be EXPANDED against the raw OCR lines — "TENDOHEAL"
    becoming "TENDOHEAL TABLETS" is fine, because every word of that was read off
    the strip. What must never happen is a substitution from the dictionary.
    """
    original = engine.drug_dict
    try:
        engine.drug_dict = [
            "PERMITOP ANTISCABIES BATHING BAR",
            "02 TABLETS",
            "EMIZ PLUS",
        ]
        raw = ["DETTOL ANTISEPTIC LIQUID"]
        assert engine._refine_name("BATHING", raw, conf=0.5) == "BATHING"
        assert engine._refine_name("ABLETS", raw, conf=0.5) == "ABLETS"
    finally:
        engine.drug_dict = original
