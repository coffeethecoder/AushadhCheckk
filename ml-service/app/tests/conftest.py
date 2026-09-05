"""Pytest fixtures and mocks for ML service unit tests."""

import importlib
import sys
from unittest.mock import MagicMock

# Stand-ins so the unit tests run in a lightweight environment without the OCR
# stack installed.
#
# Only what is genuinely MISSING gets mocked. The previous check —
# `if mod_name not in sys.modules` — ran before anything had imported these, so
# it replaced libraries that were installed and working. That is not a neutral
# substitution: a mocked `rapidfuzz` returns a MagicMock from every scorer, and
# a MagicMock compares greater than any threshold, so every word scored as a
# corporate suffix and every medicine name was judged invalid. A mocked
# `dateparser` likewise returns a MagicMock where a formatted date belongs.
#
# Tests that pass only because a dependency was replaced by something
# permissive are worse than no tests.
for mod_name in (
    "cv2",
    "numpy",
    "spacy",
    "scispacy",
    "dateparser",
    "rapidfuzz",
    "rapidocr_onnxruntime",
):
    try:
        importlib.import_module(mod_name)
    except ImportError:
        sys.modules[mod_name] = MagicMock()

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _deterministic_engine(monkeypatch):
    """Run the unit suite on the deterministic engine.

    `ocr-hybrid` is the product default and is what a real scan uses. It is the
    wrong thing for this suite: every extraction assertion would depend on a
    0.5B model's phrasing, so `drug_name == "PARACETAMOL TABLETS IP 500MG"`
    turns into a test that fails when the model says "Paracetamol" instead —
    which it does. Tests would also load model weights and take seconds each.

    This pins what the tests MEASURE, not what the product DOES. The hybrid's
    own behaviour is covered in test_hybrid.py, which stubs both engines so it
    asserts the merge rules rather than any model's output.
    """
    monkeypatch.setenv("OCR_ENGINE", "ocr-rules")
