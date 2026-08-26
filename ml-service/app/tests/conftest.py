"""Pytest fixtures and mocks for ML service unit tests."""

import sys
from unittest.mock import MagicMock

# Ensure cv2, numpy, spacy, etc. can be loaded in lightweight unit test environments
for mod_name in (
    "cv2",
    "numpy",
    "spacy",
    "scispacy",
    "dateparser",
    "rapidfuzz",
    "rapidocr_onnxruntime",
):
    if mod_name not in sys.modules:
        sys.modules[mod_name] = MagicMock()
