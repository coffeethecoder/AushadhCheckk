"""Packaging observation tests (Zone 4, Invariants I1 and I5).

Two things are under test, and the second matters more than the first.

**The checks are right.** Date order, expiry, batch-on-label and manufacturer
recognition each report what was seen.

**The checks never become a verdict.** I5 forbids emitting "counterfeit" or
"genuine", and I1 forbids anything here influencing the recall verdict. A scan
of a recalled batch with perfect packaging is still recalled; a scan with
alarming packaging and no published alert is still `no_alert_on_record`.
"""

import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import clear_all_limiters
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.models.source import Source
from app.services.packaging_service import PackagingService

STRIP = [
    "METRONIDAZOLE TABLETS IP 400mg",
    "B.No: AM825005",
    "Mfg: 04/2025   Exp: 03/2029",
    "Mfg. Lic. No: 25/UA/2011",
    "CALS LTD",
]


@pytest.fixture(autouse=True)
def _reset():
    clear_all_limiters()
    yield
    clear_all_limiters()


def _outcomes(analysis) -> dict[str, str]:
    return {c.id: c.outcome for c in analysis.checks}


async def _recalled_batch(db: AsyncSession) -> tuple[str, str]:
    """One genuinely recalled batch. Returns (batch_number, manufacturer)."""
    unique = uuid.uuid4().hex[:8].upper()
    batch_number = f"PKG{unique}"
    maker = f"CALS LTD {unique}"

    medicine = Medicine(brand_name=f"Metronidazole {unique}")
    manufacturer = Manufacturer(name=maker)
    db.add_all([medicine, manufacturer])
    await db.flush()
    batch = Batch(
        batch_number=batch_number,
        medicine_id=medicine.id,
        manufacturer_id=manufacturer.id,
    )
    source = Source(
        authority="CDSCO",
        document_name=f"NSQ_{unique}.pdf",
        file_hash=uuid.uuid4().hex,
        ingested_at=datetime.now(UTC),
    )
    db.add_all([batch, source])
    await db.flush()
    db.add(
        CDSCOAlert(
            batch_id=batch.id,
            source_id=source.id,
            drug_name_reported=medicine.brand_name,
            manufacturer_reported=maker,
            nsq_reason="Failed dissolution test",
            alert_date=date(2026, 8, 1),
        )
    )
    await db.commit()
    return batch_number, maker


# ---------------------------------------------------------------------------
# No photo, no packaging panel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manual_entry_has_no_packaging(client: AsyncClient):
    """A manual batch entry has no packaging to examine.

    Null rather than an empty analysis: an empty panel would imply we looked at
    the strip and had nothing to say.
    """
    body = (
        await client.post("/scan/manual", json={"batchNumber": "PKG-MANUAL-01"})
    ).json()
    assert body["packaging"] is None


@pytest.mark.asyncio
async def test_empty_raw_text_is_treated_as_no_photo(db_session: AsyncSession):
    assert (
        await PackagingService(db_session).analyse(
            raw_text=[],
            batch_number="X",
            manufacturer=None,
            mfg_date=None,
            exp_date=None,
        )
        is None
    )


# ---------------------------------------------------------------------------
# The observations themselves
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_normal_strip_reads_as_consistent(db_session: AsyncSession):
    """The ordinary case: dates sane, batch present, markers found."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="AM825005",
        manufacturer="CALS LTD",
        mfg_date="04/2025",
        exp_date="03/2029",
    )

    outcomes = _outcomes(analysis)
    assert outcomes["date_order"] == "consistent"
    assert outcomes["expiry_passed"] == "consistent"
    assert outcomes["batch_on_label"] == "consistent"
    assert outcomes["batch_marker"] == "consistent"
    assert outcomes["licence_marker"] == "consistent"


@pytest.mark.asyncio
async def test_expiry_before_manufacture_is_flagged(db_session: AsyncSession):
    """The strongest signal available without a model — and impossible on a real strip."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="AM825005",
        manufacturer=None,
        mfg_date="04/2029",
        exp_date="03/2025",
    )

    check = next(c for c in analysis.checks if c.id == "date_order")
    assert check.outcome == "outside_tolerance"
    assert "misread digit" in (
        check.note or ""
    ), "the likeliest cause is stated, not forgery"


@pytest.mark.asyncio
async def test_already_expired_is_reported_not_advised(db_session: AsyncSession):
    """I6: we state the date. What to do about the medicine is a pharmacist's call."""
    past = (datetime.now(UTC).date() - timedelta(days=60)).strftime("%m/%Y")
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="AM825005",
        manufacturer=None,
        mfg_date="01/2020",
        exp_date=past,
    )

    check = next(c for c in analysis.checks if c.id == "expiry_passed")
    assert check.outcome == "outside_tolerance"
    note = (check.note or "").lower()
    assert "pharmacist" in note
    for advice in ("do not take", "stop taking", "discard", "throw"):
        assert advice not in note, f"packaging note gave advice: {advice!r}"


@pytest.mark.asyncio
async def test_batch_number_not_on_the_strip_is_flagged(db_session: AsyncSession):
    """Catches a hand-edited batch number, or the wrong strip in frame."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="ZZ999999",
        manufacturer=None,
        mfg_date="04/2025",
        exp_date="03/2029",
    )
    assert _outcomes(analysis)["batch_on_label"] == "outside_tolerance"


@pytest.mark.asyncio
async def test_batch_matches_despite_punctuation_differences(db_session: AsyncSession):
    """`CFX/22B/O091` on the strip and `CFX22BO091` confirmed are the same batch."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=["B.No: CFX/22B/O091", "Exp: 03/2029", "Mfg: 04/2025"],
        batch_number="CFX22BO091",
        manufacturer=None,
        mfg_date="04/2025",
        exp_date="03/2029",
    )
    assert _outcomes(analysis)["batch_on_label"] == "consistent"


@pytest.mark.asyncio
async def test_unknown_manufacturer_is_not_reported_as_suspicious(
    db_session: AsyncSession,
):
    """CDSCO lists only makers whose samples were tested — most are absent.

    Treating "not in the alert data" as a warning would flag the majority of
    legitimate manufacturers in India.
    """
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="AM825005",
        manufacturer="Some Unlisted Pharma Pvt Ltd",
        mfg_date="04/2025",
        exp_date="03/2029",
    )

    check = next(c for c in analysis.checks if c.id == "manufacturer_known")
    assert (
        check.outcome == "not_assessed"
    ), "absence of data is not evidence of a problem"
    assert "most manufacturers are not" in (check.note or "").lower()


@pytest.mark.asyncio
async def test_missing_markers_are_not_assessed_not_defects(db_session: AsyncSession):
    """OCR misses small print constantly; a partial photo legitimately lacks it."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=["METRONIDAZOLE 400mg"],
        batch_number=None,
        manufacturer=None,
        mfg_date=None,
        exp_date=None,
    )

    outcomes = _outcomes(analysis)
    assert outcomes["licence_marker"] == "not_assessed"
    assert outcomes["expiry_marker"] == "not_assessed"
    assert (
        "outside_tolerance" not in outcomes.values()
    ), "an unreadable photo must not produce warnings"


# ---------------------------------------------------------------------------
# Invariants I5 and I1 — the part that matters
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_check_ever_says_genuine_or_counterfeit(db_session: AsyncSession):
    """I5. The vocabulary is constrained by the schema, and the prose too."""
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="ZZ999999",
        manufacturer="Unlisted Pharma",
        mfg_date="04/2029",
        exp_date="03/2025",
    )

    assert (
        analysis.model_accuracy is None
    ), "no model ran — a number here would be invented"
    assert analysis.test_set_size is None

    for check in analysis.checks:
        assert check.outcome in {"consistent", "outside_tolerance", "not_assessed"}
        text = f"{check.label} {check.note or ''}".lower()
        # Unambiguous: no innocent reading of these on a packaging panel.
        for banned in ("counterfeit", "fake", "genuine", "authentic", "safe", "unsafe"):
            assert banned not in text, f"{check.id} used forbidden word {banned!r}"

        # "pass" and "fail" only in their VERDICT sense. "has not passed" is
        # about a date elapsing — a statement of fact, and exactly what we want.
        for verdict_word in (r"\bpass\b", r"\bfail\b", r"\bfailed\b"):
            assert (
                re.search(verdict_word, text) is None
            ), f"{check.id} rendered a pass/fail verdict"


@pytest.mark.asyncio
async def test_packaging_does_not_change_the_verdict(
    client: AsyncClient, db_session: AsyncSession
):
    """I1: the verdict is a registry lookup, and packaging is a sibling of it.

    Same recalled batch, twice: once with a clean strip, once with a strip that
    fails every check. The verdict is identical.
    """
    batch_number, maker = await _recalled_batch(db_session)

    clean = await client.post(
        "/scan/verify",
        json={
            "batchNumber": batch_number,
            "manufacturer": maker,
            "mfgDate": "04/2025",
            "expDate": "03/2029",
            "rawText": [f"B.No: {batch_number}", "Mfg: 04/2025 Exp: 03/2029", maker],
        },
    )
    alarming = await client.post(
        "/scan/verify",
        json={
            "batchNumber": batch_number,
            "manufacturer": maker,
            "mfgDate": "04/2029",
            "expDate": "03/2025",
            "rawText": ["nothing that matches anything at all"],
        },
    )

    assert clean.json()["verdict"] == "recalled"
    assert (
        alarming.json()["verdict"] == "recalled"
    ), "packaging must not influence the verdict"
    assert alarming.json()["matchedRecord"] is not None

    # And the observations did differ, so the test is actually exercising them.
    clean_outcomes = {
        c["id"]: c["outcome"] for c in clean.json()["packaging"]["checks"]
    }
    bad_outcomes = {
        c["id"]: c["outcome"] for c in alarming.json()["packaging"]["checks"]
    }
    assert clean_outcomes["batch_on_label"] == "consistent"
    assert bad_outcomes["batch_on_label"] == "outside_tolerance"


@pytest.mark.asyncio
async def test_alarming_packaging_does_not_make_an_unmatched_batch_recalled(
    client: AsyncClient,
):
    """The other direction: bad packaging never manufactures a recall."""
    body = (
        await client.post(
            "/scan/verify",
            json={
                "batchNumber": f"PKGNONE{uuid.uuid4().hex[:6].upper()}",
                "mfgDate": "04/2029",
                "expDate": "03/2025",
                "rawText": ["B.No: SOMETHINGELSE", "Exp: 03/2025"],
            },
        )
    ).json()

    assert body["verdict"] == "no_alert_on_record"
    assert body["packaging"] is not None
    assert any(c["outcome"] == "outside_tolerance" for c in body["packaging"]["checks"])


@pytest.mark.asyncio
async def test_raw_text_is_bounded(db_session: AsyncSession):
    """Untrusted OCR text is capped before any check reads it."""
    service = PackagingService(db_session)
    flood = await service.analyse(
        raw_text=["x" * 5000] * 500,
        batch_number="AM825005",
        manufacturer=None,
        mfg_date=None,
        exp_date=None,
    )
    ordinary = await service.analyse(
        raw_text=["x"],
        batch_number="AM825005",
        manufacturer=None,
        mfg_date=None,
        exp_date=None,
    )
    assert flood is not None and ordinary is not None
    # The check list is a fixed set, so a caller cannot grow the response — or
    # the work done building it — by sending more text.
    assert len(flood.checks) == len(ordinary.checks)


# ---------------------------------------------------------------------------
# The observations reach the result screen
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_observations_survive_to_the_result_screen(client: AsyncClient):
    """The panel is fetched through GET /scan/{id}, not from the verify response.

    This regressed silently once already: `get_scan` rebuilt the response
    without `packaging`, so every check was computed and thrown away and the
    screen always read "no packaging checks ran". Stored on the row and replayed,
    for the same reason the verdict is — a user revisiting a scan sees what they
    were shown, not a fresh interpretation.
    """
    verify = (
        await client.post(
            "/scan/verify",
            json={
                "batchNumber": "PKGPERSIST01",
                "mfgDate": "04/2025",
                "expDate": "03/2029",
                "rawText": ["B.No: PKGPERSIST01", "Mfg: 04/2025 Exp: 03/2029"],
            },
        )
    ).json()

    replay = (await client.get(f"/scan/{verify['id']}")).json()

    assert verify["packaging"] is not None
    assert (
        replay["packaging"] is not None
    ), "the result screen would show an empty panel"
    assert len(replay["packaging"]["checks"]) == len(verify["packaging"]["checks"])


# ---------------------------------------------------------------------------
# Print alignment — measurements in, conclusions authored here
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        ({"skewSpreadDegrees": 0.4, "linesMeasured": 6}, "consistent"),
        ({"skewSpreadDegrees": 11.5, "linesMeasured": 6}, "outside_tolerance"),
        ({"skewSpreadDegrees": None, "linesMeasured": 2}, "not_assessed"),
        (None, "not_assessed"),
    ],
)
@pytest.mark.asyncio
async def test_print_alignment_outcomes(client: AsyncClient, evidence, expected: str):
    """A uniformly tilted photo is not a suspicious strip.

    The measurement is the SPREAD of baseline angles, not their magnitude —
    holding the phone at an angle skews every line equally.
    """
    payload = {
        "batchNumber": f"PKGALIGN{uuid.uuid4().hex[:6].upper()}",
        "rawText": ["B.No: X", "Exp: 03/2029"],
    }
    if evidence is not None:
        payload["packagingEvidence"] = evidence

    body = (await client.post("/scan/verify", json=payload)).json()
    check = next(c for c in body["packaging"]["checks"] if c["id"] == "print_alignment")
    assert check["outcome"] == expected


@pytest.mark.asyncio
async def test_a_client_cannot_author_its_own_observation(client: AsyncClient):
    """Measurements round-trip through the client; conclusions never do.

    Zone 4 carries our name and (eventually) our measured accuracy, so a forged
    "everything passed" panel would be a fabricated credential — a different and
    worse thing than the tampering `rawText` already permits, which can only
    suppress a warning. The server writes every label the user reads.
    """
    body = (
        await client.post(
            "/scan/verify",
            json={
                "batchNumber": "PKGFORGE01",
                "rawText": ["B.No: PKGFORGE01"],
                "packagingEvidence": {
                    "skewSpreadDegrees": 0.0,
                    "linesMeasured": 6,
                    "outcome": "consistent",
                    "confidence": 1.0,
                    "label": "Everything is perfect",
                },
            },
        )
    ).json()

    labels = [c["label"] for c in body["packaging"]["checks"]]
    assert "Everything is perfect" not in labels
    assert all(
        c["confidence"] is None or c["confidence"] <= 0.95
        for c in body["packaging"]["checks"]
    )


@pytest.mark.asyncio
async def test_evidence_is_bounded(client: AsyncClient):
    """It arrives from a client, so it is hostile until validated (§3.3)."""
    response = await client.post(
        "/scan/verify",
        json={
            "batchNumber": "PKGBOUND01",
            "rawText": ["B.No: X"],
            "packagingEvidence": {"skewSpreadDegrees": 4000.0, "linesMeasured": -3},
        },
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Medicine-name spelling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_known_medicine_name_reads_as_consistent(
    client: AsyncClient, db_session: AsyncSession
):
    """Matched against ~4,900 names from our own registry, not a bundled list."""
    _, maker = await _recalled_batch(db_session)
    known = (
        await db_session.execute(select(Medicine.brand_name).limit(1))
    ).scalar_one()

    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP, batch_number="AM825005", drug_name=known, manufacturer=maker
    )
    check = next(c for c in analysis.checks if c.id == "drug_name_known")
    assert check.outcome == "consistent"


@pytest.mark.asyncio
async def test_unknown_medicine_name_is_not_a_warning(db_session: AsyncSession):
    """The registry lists only medicines whose samples were tested.

    Flagging an unlisted one would fire on the majority of genuine scans, which
    is exactly the mistake the manufacturer check was written to avoid.
    """
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP,
        batch_number="AM825005",
        drug_name="Zzzqqx Completely Invented Compound",
    )
    check = next(c for c in analysis.checks if c.id == "drug_name_known")
    assert check.outcome == "not_assessed"
    assert "most are not" in (check.note or "").lower()


# ---------------------------------------------------------------------------
# Manufacturer logo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        # Nothing measured — the normal case until reference crops are added.
        (None, "not_assessed"),
        ({"referencesAvailable": 0}, "not_assessed"),
        # References exist but none matched. Still not a finding.
        ({"referencesAvailable": 4}, "not_assessed"),
        (
            {"logoMatchRatio": 0.42, "logoBrand": "cipla", "referencesAvailable": 4},
            "consistent",
        ),
        # A weak match is NOT a match. Measured against the reference set,
        # unrelated brands reach 0.075, and on a genuine Abbott product the
        # correct reference scored 0.065 — BEHIND an unrelated company. Anything
        # at this level is noise, so the check abstains rather than confirm a
        # coincidence under our own name.
        (
            {"logoMatchRatio": 0.05, "logoBrand": "cipla", "referencesAvailable": 4},
            "not_assessed",
        ),
    ],
)
@pytest.mark.asyncio
async def test_logo_outcomes(client: AsyncClient, evidence, expected: str):
    """A brand we hold no crop for is NOT a mismatch.

    We have reference images for a handful of manufacturers out of thousands,
    so absence is a fact about our collection. Reporting it as a failed check
    would accuse a named company on the strength of our own incomplete data —
    the same reasoning that keeps `manufacturer_known` off a warning.
    """
    payload = {
        "batchNumber": f"PKGLOGO{uuid.uuid4().hex[:6].upper()}",
        "rawText": ["B.No: X", "CIPLA LTD"],
    }
    if evidence is not None:
        payload["packagingEvidence"] = evidence

    body = (await client.post("/scan/verify", json=payload)).json()
    check = next(c for c in body["packaging"]["checks"] if c["id"] == "logo_geometry")
    assert check["outcome"] == expected
    assert "counterfeit" not in (check["note"] or "").lower()


@pytest.mark.asyncio
async def test_the_logo_check_never_fails_a_strip(client: AsyncClient):
    """There is no `outside_tolerance` branch, and that is deliberate.

    Calling a logo wrong needs a validation set of genuine strips shot in bad
    light. We have five clean photos. A threshold guessed from those would fire
    on glare and accuse a named manufacturer, so the check confirms or abstains.
    """
    for ratio in (0.0, 0.001, 0.05, 1.0):
        body = (
            await client.post(
                "/scan/verify",
                json={
                    "batchNumber": f"PKGNOFAIL{uuid.uuid4().hex[:5].upper()}",
                    "rawText": ["B.No: X"],
                    "packagingEvidence": {
                        "logoMatchRatio": ratio,
                        "logoBrand": "cipla",
                        "referencesAvailable": 4,
                    },
                },
            )
        ).json()
        check = next(
            c for c in body["packaging"]["checks"] if c["id"] == "logo_geometry"
        )
        assert (
            check["outcome"] != "outside_tolerance"
        ), f"ratio {ratio} accused the strip"


@pytest.mark.asyncio
async def test_a_failed_logo_does_not_move_the_verdict(
    client: AsyncClient, db_session: AsyncSession
):
    """Invariant I1, stated where it is most tempting to break.

    The logo row is the most verdict-like thing on this screen, and the one a
    reader is likeliest to read as a ruling on authenticity. It has no path to
    `verdict` — that is a registry lookup and nothing else.
    """
    batch, _ = await _recalled_batch(db_session)

    body = (
        await client.post(
            "/scan/verify",
            json={
                "batchNumber": batch,
                "rawText": ["B.No: " + batch],
                "packagingEvidence": {"referencesAvailable": 4},
            },
        )
    ).json()

    assert body["verdict"] == "recalled"
    logo = next(c for c in body["packaging"]["checks"] if c["id"] == "logo_geometry")
    assert logo["outcome"] == "not_assessed"


@pytest.mark.asyncio
async def test_every_check_carries_a_translation_key(client: AsyncClient):
    """The UI ships in English, Hindi and Marathi; these strings are written here.

    Without a key there is nothing for the frontend to look up, so a Hindi user
    reads an English row. Labels key off `id`, which is already stable; notes
    need one of their own because the wording varies by branch.
    """
    body = (
        await client.post(
            "/scan/verify",
            json={
                "batchNumber": "PKGI18N01",
                "mfgDate": "04/2029",
                "expDate": "03/2025",
                "rawText": ["B.No: SOMETHINGELSE"],
                "packagingEvidence": {"skewSpreadDegrees": 30.0, "linesMeasured": 9},
            },
        )
    ).json()

    for check in body["packaging"]["checks"]:
        assert check["id"], "labels are translated off the id"
        if check["note"]:
            assert check["noteKey"], f"{check['id']} has an untranslatable note"


@pytest.mark.asyncio
async def test_run_together_words_are_not_a_spelling_problem(db_session: AsyncSession):
    """The reader drops spaces; that is our failure, not the strip's.

    A real scan of med2.jpeg returned "METRONIDAZOLETABLETS" for a genuine
    Metronidazole strip. Word-based matching scores that at 80 — inside the
    near-miss band — so the user was shown an amber row telling them to check
    their spelling against the packet. Comparing with spaces removed scores it
    100 and the row goes quiet.
    """
    known = (
        await db_session.execute(select(Medicine.brand_name).limit(1))
    ).scalar_one()
    run_together = known.replace(" ", "")

    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP, batch_number="AM825005", drug_name=run_together
    )
    check = next(c for c in analysis.checks if c.id == "drug_name_known")
    assert check.outcome == "consistent"


@pytest.mark.asyncio
async def test_a_short_fragment_does_not_count_as_a_match(db_session: AsyncSession):
    """The despaced comparison is a substring test, so short reads are excluded.

    Without the length floor, "PARA" matches "Paracetamol Tablets IP" at 100 and
    we would claim a name match on four characters of a glare-obscured strip.
    """
    analysis = await PackagingService(db_session).analyse(
        raw_text=STRIP, batch_number="AM825005", drug_name="PARA"
    )
    check = next(c for c in analysis.checks if c.id == "drug_name_known")
    assert check.outcome != "consistent"
