"""Tests for CDSCO dataset validation, structure checking, and anomaly detection."""

import tempfile
from pathlib import Path

from app.core.normalization import normalize_batch_number, normalize_manufacturer_name
from app.services.dataset_validator import CDSCODatasetValidator


def test_1_valid_dataset_structure():
    """Test 1: Valid dataset parses with PASS status and correct counts."""
    data = {
        "drug_name": ["Paracetamol Tablets 500mg", "Amoxicillin 500mg"],
        "batch_number": ["PCT-101", "AMX-202"],
        "manufacturer": ["Sun Pharma Ltd.", "Cipla Ltd."],
        "mfg_date": ["2025-01-01", "2024-06-01"],
        "exp_date": ["2027-12-01", "2026-05-01"],
        "nsq_result": ["Fails dissolution", "Fails assay"],
        "reporting_lab": ["CDSCO lab", "State lab"],
        "reported_by": ["CDL Kolkata", "RDTL Guwahati"],
        "source_month": ["Jan-2025", "Jun-2024"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.total_records == 2
    assert report.is_valid_json is True
    assert report.list_lengths_consistent is True
    assert report.status == "PASS"
    assert len(report.critical_errors) == 0


def test_2_unequal_list_lengths():
    """Test 2: Dataset with unequal list lengths is flagged with critical error."""
    data = {
        "drug_name": ["Drug A", "Drug B"],
        "batch_number": ["B1"],  # Length 1 instead of 2
        "manufacturer": ["Mfg A", "Mfg B"],
        "nsq_result": ["Reason A", "Reason B"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.list_lengths_consistent is False
    assert report.status == "FAILED"
    assert any("Inconsistent list lengths" in err for err in report.critical_errors)


def test_3_missing_required_fields():
    """Test 3: Missing or empty drug_name, batch, manufacturer, or reason are flagged."""
    data = {
        "drug_name": ["", "Valid Drug"],
        "batch_number": ["B101", "   "],
        "manufacturer": ["Mfg 1", ""],
        "nsq_result": ["", "Failed dissolution"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.missing_drug_name == 1
    assert report.missing_batch_number == 1
    assert report.missing_manufacturer == 1
    assert report.missing_nsq_result == 1
    assert report.status == "REVIEW REQUIRED"


def test_4_invalid_dates():
    """Test 4: Unparseable date strings are detected and recorded."""
    data = {
        "drug_name": ["Drug A", "Drug B"],
        "batch_number": ["B1", "B2"],
        "manufacturer": ["Mfg A", "Mfg B"],
        "mfg_date": ["invalid-date-xyz", "2025-01-01"],
        "exp_date": ["2027-01-01", "not_a_date"],
        "nsq_result": ["Reason A", "Reason B"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.invalid_mfg_dates == 1
    assert report.invalid_exp_dates == 1
    assert report.status == "REVIEW REQUIRED"


def test_5_expiry_before_manufacturing_date():
    """Test 5: Expiry date preceding manufacturing date is detected."""
    data = {
        "drug_name": ["Drug A"],
        "batch_number": ["B1"],
        "manufacturer": ["Mfg A"],
        "mfg_date": ["2025-06-01"],
        "exp_date": ["2024-05-01"],  # Exp before mfg
        "nsq_result": ["Reason A"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.expiry_before_mfg == 1
    assert report.status == "REVIEW REQUIRED"
    assert any(issue.category == "EXPIRY_BEFORE_MFG" for issue in report.sample_issues)


def test_6_batch_normalization_in_validation():
    """Test 6: Batch numbers are normalized and whitespace-stripped."""
    assert normalize_batch_number("  pct - 2401 ") == "PCT-2401"
    assert normalize_batch_number(" ab 1234 ") == "AB1234"

    data = {
        "drug_name": ["Drug A", "Drug A"],
        "batch_number": ["  AB 123 ", "AB123"],
        "manufacturer": ["Mfg A", "Mfg A"],
        "nsq_result": ["Reason A", "Reason A"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.unique_raw_batches == 2
    assert report.unique_norm_batches == 1


def test_7_manufacturer_normalization_in_validation():
    """Test 7: Manufacturer normalization reduces raw prefix variations."""
    assert normalize_manufacturer_name("M/s Sun Pharma Ltd.") == "SUN PHARMA LTD."

    data = {
        "drug_name": ["Drug A", "Drug A"],
        "batch_number": ["B1", "B2"],
        "manufacturer": ["M/s Sun Pharma Ltd.", "SUN PHARMA LTD."],
        "nsq_result": ["Reason A", "Reason A"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.unique_raw_mfgs == 2
    assert report.unique_norm_mfgs == 1


def test_8_duplicate_detection():
    """Test 8: Exact duplicate rows and duplicate batch identities are detected."""
    data = {
        "drug_name": ["Drug A", "Drug A", "Drug A"],
        "batch_number": ["B100", "B100", "  b100 "],
        "manufacturer": ["Mfg A", "Mfg A", "M/s Mfg A"],
        "mfg_date": ["2025-01-01", "2025-01-01", "2025-01-01"],
        "exp_date": ["2027-01-01", "2027-01-01", "2027-01-01"],
        "nsq_result": ["Fails assay", "Fails assay", "Fails assay"],
        "source_month": ["Jan-2025", "Jan-2025", "Jan-2025"],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.exact_duplicate_rows == 1
    assert report.duplicate_batch_identity_count == 2
    assert report.unique_batch_identities == 1


def test_9_empty_dataset():
    """Test 9: Empty dataset is flagged as critical error."""
    data = {
        "drug_name": [],
        "batch_number": [],
        "manufacturer": [],
        "nsq_result": [],
    }
    validator = CDSCODatasetValidator()
    report = validator.validate_data(data)

    assert report.total_records == 0
    assert report.status == "FAILED"
    assert any("0 records" in err for err in report.critical_errors)


def test_10_invalid_json_structure():
    """Test 10: Non-dict or corrupted JSON files return critical error."""
    validator = CDSCODatasetValidator()

    # Test top-level non-dict
    report_list = validator.validate_data(["not", "a", "dict"])
    assert report_list.status == "FAILED"

    # Test corrupted file
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
        tf.write("{ this is not valid json")
        temp_path = tf.name

    try:
        report_file = validator.validate_file(temp_path)
        assert report_file.is_valid_json is False
        assert report_file.status == "FAILED"
    finally:
        Path(temp_path).unlink()
