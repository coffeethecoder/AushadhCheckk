"""The hybrid engine's one non-negotiable: the LLM cannot reach the batch number.

Measured over the 12-photo baseline, the LLM gets 7 of 12 batch numbers WRONG
against the regex engine's 1. A wrong batch number is not a blank field — it
resolves to some other medicine's recall and produces a confident, specific,
incorrect verdict. So the hybrid takes the LLM's drug_name and nothing that
identifies the batch.

These tests drive the merge directly with a stubbed LLM, so they assert the
boundary itself rather than the accuracy of any particular model.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from app.ocr import hybrid

REGEX_RESULT: dict[str, Any] = {
    "drug_name": "Glipvas",
    "generic_name": None,
    "composition": [],
    "mfg_name": "Signature Phytochemical Industries",
    "manufacturer": "Signature Phytochemical Industries",
    "batch_number": "516-013",
    "mfg_date": "12/2025",
    "exp_date": "11/2028",
    "raw_text": ["BATCH No.:516-013", "MFG.DATE:12/2025", "EXPIRY DATE 11/2028"],
    "confidence": {},
}

# What a 0.5B model actually produced for this photo: a plausible-looking,
# largely wrong reading, reported at 95% confidence.
LLM_RESULT: dict[str, Any] = {
    "drug_name": "Vildagliptin and Metformin HCl Tablets",
    "generic_name": "Vildagliptin + Metformin",
    "composition": [{"name": "Vildagliptin", "strength": "50mg"}],
    "mfg_name": "GLIPVASMET",
    "manufacturer": "GLIPVASMET",
    "batch_number": "999-BOGUS",
    "mfg_date": "01/1999",
    "exp_date": "11/2020",
}


@pytest.fixture
def stub_engines(monkeypatch):
    """Replace both engines so the merge is tested, not the models."""
    monkeypatch.setattr(
        "app.ocr.field_extraction.extract_medicine_info",
        lambda _b: dict(REGEX_RESULT),
        raising=False,
    )

    engine = types.SimpleNamespace(_llm_parse_json=lambda _lines: dict(LLM_RESULT))
    module = types.ModuleType("app.vlm.imgvlm")
    module._engine = engine  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.vlm.imgvlm", module)
    return module


def test_llm_never_overwrites_the_batch_number(stub_engines):
    """The whole reason the hybrid is safe."""
    out = hybrid.extract_hybrid(b"x")
    assert out["batch_number"] == "516-013", "the LLM must not touch the batch number"


def test_llm_never_overwrites_the_dates(stub_engines):
    """An LLM date of 11/2020 for a 12/2025 manufacture is not merely wrong.

    It is impossible, and nothing downstream checks that. Dates stay with the
    engine that got 10/12 and 8/12 with zero wrong answers.
    """
    out = hybrid.extract_hybrid(b"x")
    assert out["mfg_date"] == "12/2025"
    assert out["exp_date"] == "11/2028"


def test_llm_never_overwrites_the_manufacturer(stub_engines):
    """`GLIPVASMET` is the brand, not the maker — a real observed field swap."""
    out = hybrid.extract_hybrid(b"x")
    assert out["manufacturer"] == "Signature Phytochemical Industries"
    assert out["mfg_name"] == "Signature Phytochemical Industries"


def test_llm_does_improve_the_drug_name(stub_engines):
    """The one field it measurably wins — otherwise the hybrid buys nothing."""
    out = hybrid.extract_hybrid(b"x")
    assert out["drug_name"] == "Vildagliptin and Metformin HCl Tablets"


def test_llm_fills_fields_regex_leaves_empty(stub_engines):
    """generic_name and composition are unattempted by regex, so anything wins."""
    out = hybrid.extract_hybrid(b"x")
    assert out["generic_name"] == "Vildagliptin + Metformin"
    assert out["composition"] == [{"name": "Vildagliptin", "strength": "50mg"}]


def test_the_two_field_lists_never_overlap():
    """A future edit must not quietly hand a protected field to the LLM."""
    assert not set(hybrid.LLM_OWNED) & set(hybrid.REGEX_ONLY)


def test_a_failing_llm_returns_the_regex_reading(monkeypatch):
    """A bonus pass that raises must not cost the user their scan."""
    monkeypatch.setattr(
        "app.ocr.field_extraction.extract_medicine_info",
        lambda _b: dict(REGEX_RESULT),
        raising=False,
    )

    def _boom(_lines):
        raise RuntimeError("model exploded")

    module = types.ModuleType("app.vlm.imgvlm")
    module._engine = types.SimpleNamespace(_llm_parse_json=_boom)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.vlm.imgvlm", module)

    out = hybrid.extract_hybrid(b"x")
    assert out["batch_number"] == "516-013"
    assert out["drug_name"] == "Glipvas", "should be the regex reading, not empty"


def test_missing_llm_dependency_returns_the_regex_reading(monkeypatch):
    """The deployed image has no torch on purpose. That must still scan."""
    monkeypatch.setattr(
        "app.ocr.field_extraction.extract_medicine_info",
        lambda _b: dict(REGEX_RESULT),
        raising=False,
    )
    monkeypatch.setitem(sys.modules, "app.vlm.imgvlm", None)

    out = hybrid.extract_hybrid(b"x")
    assert out["batch_number"] == "516-013"
    assert out["drug_name"] == "Glipvas"


def test_no_ocr_lines_skips_the_llm_entirely(monkeypatch):
    """Nothing to structure means no reason to spend a model call."""
    empty = dict(REGEX_RESULT, raw_text=[])
    monkeypatch.setattr(
        "app.ocr.field_extraction.extract_medicine_info",
        lambda _b: dict(empty),
        raising=False,
    )
    called = False

    def _tracked(_lines):
        nonlocal called
        called = True
        return dict(LLM_RESULT)

    module = types.ModuleType("app.vlm.imgvlm")
    module._engine = types.SimpleNamespace(_llm_parse_json=_tracked)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.vlm.imgvlm", module)

    hybrid.extract_hybrid(b"x")
    assert not called, "the LLM should not be called with no text"


# ---------------------------------------------------------------------------
# `hybrid` is the default, and degrades to `regex` wherever torch is absent —
# the deployed image, on purpose. A service that reports the engine it was ASKED
# for, rather than the one it resolved, is how you demonstrate a pipeline that
# is not running. These pin the difference.
# ---------------------------------------------------------------------------


def test_hybrid_is_the_default():
    """The most accurate measured configuration, 80.0% against regex's 76.7%."""
    from app.ocr import engine_select

    assert engine_select.DEFAULT_ENGINE == engine_select.HYBRID


def test_effective_engine_falls_back_when_torch_is_absent(monkeypatch):
    """Configured hybrid, no torch: it runs regex, and must say so."""
    from app.ocr import engine_select

    monkeypatch.setenv("OCR_ENGINE", "ocr-hybrid")
    monkeypatch.setattr(engine_select, "llm_available", lambda: False)

    assert engine_select.selected_engine() == "ocr-hybrid", "the request is unchanged"
    assert engine_select.effective_engine() == "ocr-rules", "but this is what runs"


def test_effective_matches_requested_when_deps_are_present(monkeypatch):
    from app.ocr import engine_select

    monkeypatch.setenv("OCR_ENGINE", "ocr-hybrid")
    monkeypatch.setattr(engine_select, "llm_available", lambda: True)
    assert engine_select.effective_engine() == "ocr-hybrid"


def test_regex_never_reports_a_fallback(monkeypatch):
    """Nothing to degrade from — the two must agree."""
    from app.ocr import engine_select

    monkeypatch.setenv("OCR_ENGINE", "ocr-rules")
    monkeypatch.setattr(engine_select, "llm_available", lambda: False)
    assert engine_select.effective_engine() == "ocr-rules"
    assert engine_select.selected_engine() == "ocr-rules"


# ---------------------------------------------------------------------------
# Salt-suffix repair. Worth 1.7 points on the baseline (80.0% -> 81.7%) because
# the grader already ignores word spacing, so one wrong letter was the entire
# difference between a match and a miss.
# ---------------------------------------------------------------------------


def test_hci_becomes_hcl():
    """The measured case: the only difference from ground truth was this letter."""
    assert (
        hybrid.normalise_salts("Vildagliptinand Metformin HCI Tablets")
        == "Vildagliptinand Metformin HCl Tablets"
    )


def test_uppercase_hcl_is_also_normalised():
    assert hybrid.normalise_salts("Metformin HCL") == "Metformin HCl"


def test_other_salts():
    assert hybrid.normalise_salts("Sodium NaCI 0.9%") == "Sodium NaCl 0.9%"
    assert hybrid.normalise_salts("Potassium KCI") == "Potassium KCl"


def test_only_whole_words_are_touched():
    """A broad I->l substitution would corrupt real names; this must not."""
    for untouched in ("HCIothing", "ARCHCI", "Amoxicillin", "Ibuprofen", "HCIX"):
        assert hybrid.normalise_salts(untouched) == untouched


def test_normalisation_is_applied_to_the_llm_drug_name(stub_engines, monkeypatch):
    """The repair has to run on the merged output, not just exist as a helper."""
    monkeypatch.setattr(
        "app.ocr.field_extraction.extract_medicine_info",
        lambda _b: dict(REGEX_RESULT),
        raising=False,
    )
    module = types.ModuleType("app.vlm.imgvlm")
    module._engine = types.SimpleNamespace(  # type: ignore[attr-defined]
        _llm_parse_json=lambda _l: dict(LLM_RESULT, drug_name="Metformin HCI Tablets")
    )
    monkeypatch.setitem(sys.modules, "app.vlm.imgvlm", module)

    assert hybrid.extract_hybrid(b"x")["drug_name"] == "Metformin HCl Tablets"
