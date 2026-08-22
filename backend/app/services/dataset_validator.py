"""Deterministic validator and dry-run analysis for CDSCO dataset files."""

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.normalization import (
    normalize_batch_number,
    normalize_drug_name,
    normalize_manufacturer_name,
    parse_date_flexible,
)


@dataclass
class RecordIssue:
    """Detailed record-level validation issue."""

    index: int
    category: str
    description: str
    raw_values: dict[str, Any]


@dataclass
class ValidationReport:
    """Structured report produced by CDSCO dataset dry-run validation."""

    file_path: str = ""
    is_valid_json: bool = True
    total_records: int = 0
    list_lengths_consistent: bool = True
    list_lengths: dict[str, int] = field(default_factory=dict)

    # Required fields checks
    missing_drug_name: int = 0
    missing_batch_number: int = 0
    missing_manufacturer: int = 0
    missing_nsq_result: int = 0

    # Date checks
    missing_mfg_date: int = 0
    missing_exp_date: int = 0
    invalid_mfg_dates: int = 0
    invalid_exp_dates: int = 0
    expiry_before_mfg: int = 0

    # Normalization metrics
    unique_raw_drugs: int = 0
    unique_norm_drugs: int = 0
    unique_raw_mfgs: int = 0
    unique_norm_mfgs: int = 0
    unique_raw_batches: int = 0
    unique_norm_batches: int = 0
    empty_norm_batches: int = 0

    # Duplicate metrics
    exact_duplicate_rows: int = 0
    unique_batch_identities: int = 0
    duplicate_batch_identity_count: int = 0
    unique_alert_identities: int = 0
    duplicate_alert_identity_count: int = 0

    # Source months
    unique_source_months: int = 0
    source_months_distribution: dict[str, int] = field(default_factory=dict)

    # Detailed issues
    critical_errors: list[str] = field(default_factory=list)
    sample_issues: list[RecordIssue] = field(default_factory=list)

    @property
    def status(self) -> str:
        """Determine validation summary status."""
        if self.critical_errors:
            return "FAILED"
        if (
            self.missing_drug_name > 0
            or self.missing_batch_number > 0
            or self.missing_manufacturer > 0
            or self.missing_nsq_result > 0
            or self.invalid_mfg_dates > 0
            or self.invalid_exp_dates > 0
            or self.expiry_before_mfg > 0
            or not self.list_lengths_consistent
        ):
            return "REVIEW REQUIRED"
        return "PASS"


class CDSCODatasetValidator:
    """Validates CDSCO datasets (both aligned-list and record-list JSON formats)."""

    REQUIRED_LIST_KEYS = (
        "drug_name",
        "batch_number",
        "manufacturer",
        "nsq_result",
    )

    ALL_ALIGNED_KEYS = (
        "drug_name",
        "batch_number",
        "manufacturer",
        "mfg_date",
        "exp_date",
        "nsq_result",
        "reporting_lab",
        "reported_by",
        "source_month",
    )

    def validate_file(self, file_path: Path | str) -> ValidationReport:
        """Load and validate a JSON dataset file."""
        path = Path(file_path)
        report = ValidationReport(file_path=str(path))

        if not path.exists():
            report.is_valid_json = False
            report.critical_errors.append(f"File not found: {path}")
            return report

        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as err:
            report.is_valid_json = False
            report.critical_errors.append(f"Invalid JSON file: {err}")
            return report

        return self.validate_data(data, report)

    def validate_data(self, data: Any, report: ValidationReport | None = None) -> ValidationReport:
        """Validate in-memory dataset payload."""
        if report is None:
            report = ValidationReport()

        if not isinstance(data, dict):
            report.critical_errors.append(
                f"Expected top-level JSON object (dict), got {type(data).__name__}"
            )
            return report

        # Check required keys
        missing_keys = [k for k in self.REQUIRED_LIST_KEYS if k not in data]
        if missing_keys:
            report.critical_errors.append(f"Missing required top-level keys: {missing_keys}")
            return report

        # Record list lengths
        list_keys = [k for k, v in data.items() if isinstance(v, list)]
        if not list_keys:
            report.critical_errors.append("No list fields found in dataset object.")
            return report

        lengths = {k: len(data[k]) for k in list_keys}
        report.list_lengths = lengths
        first_len = lengths[list_keys[0]]

        if any(length != first_len for length in lengths.values()):
            report.list_lengths_consistent = False
            report.critical_errors.append(
                f"Inconsistent list lengths across dataset keys: {lengths}"
            )
            return report

        report.total_records = first_len
        if first_len == 0:
            report.critical_errors.append("Dataset contains 0 records.")
            return report

        # Extract values across records
        raw_drugs = [str(x) if x is not None else "" for x in data.get("drug_name", [])]
        raw_batches = [str(x) if x is not None else "" for x in data.get("batch_number", [])]
        raw_mfgs = [str(x) if x is not None else "" for x in data.get("manufacturer", [])]
        raw_nsq = [str(x) if x is not None else "" for x in data.get("nsq_result", [])]
        raw_mfg_dates = data.get("mfg_date", [None] * first_len)
        raw_exp_dates = data.get("exp_date", [None] * first_len)
        raw_source_months = [
            str(x) if x is not None else "" for x in data.get("source_month", [""] * first_len)
        ]

        # 1. Required field checks & normalization
        norm_drugs: list[str] = []
        norm_batches: list[str] = []
        norm_mfgs: list[str] = []

        for i in range(first_len):
            d_val = raw_drugs[i]
            b_val = raw_batches[i]
            m_val = raw_mfgs[i]
            n_val = raw_nsq[i]

            if not d_val.strip():
                report.missing_drug_name += 1
                report.sample_issues.append(
                    RecordIssue(i, "MISSING_DRUG_NAME", "Empty drug_name", {"index": i})
                )
            if not b_val.strip():
                report.missing_batch_number += 1
                report.sample_issues.append(
                    RecordIssue(i, "MISSING_BATCH", "Empty batch_number", {"index": i})
                )
            if not m_val.strip():
                report.missing_manufacturer += 1
                report.sample_issues.append(
                    RecordIssue(i, "MISSING_MANUFACTURER", "Empty manufacturer", {"index": i})
                )
            if not n_val.strip():
                report.missing_nsq_result += 1
                report.sample_issues.append(
                    RecordIssue(i, "MISSING_NSQ_RESULT", "Empty nsq_result", {"index": i})
                )

            nb = normalize_batch_number(b_val)
            nd = normalize_drug_name(d_val)
            nm = normalize_manufacturer_name(m_val)

            if not nb and b_val.strip():
                report.empty_norm_batches += 1

            norm_batches.append(nb)
            norm_drugs.append(nd)
            norm_mfgs.append(nm)

            # Date checks
            m_raw = raw_mfg_dates[i]
            e_raw = raw_exp_dates[i]

            m_dt = None
            e_dt = None

            if m_raw is None or not str(m_raw).strip():
                report.missing_mfg_date += 1
            else:
                m_dt = parse_date_flexible(str(m_raw))
                if m_dt is None:
                    report.invalid_mfg_dates += 1
                    report.sample_issues.append(
                        RecordIssue(
                            i,
                            "INVALID_MFG_DATE",
                            f"Cannot parse mfg_date '{m_raw}'",
                            {"mfg_date": m_raw},
                        )
                    )

            if e_raw is None or not str(e_raw).strip():
                report.missing_exp_date += 1
            else:
                e_dt = parse_date_flexible(str(e_raw))
                if e_dt is None:
                    report.invalid_exp_dates += 1
                    report.sample_issues.append(
                        RecordIssue(
                            i,
                            "INVALID_EXP_DATE",
                            f"Cannot parse exp_date '{e_raw}'",
                            {"exp_date": e_raw},
                        )
                    )

            if m_dt and e_dt and e_dt < m_dt:
                report.expiry_before_mfg += 1
                report.sample_issues.append(
                    RecordIssue(
                        i,
                        "EXPIRY_BEFORE_MFG",
                        f"Expiry date ({e_dt}) is before manufacturing date ({m_dt})",
                        {"mfg_date": str(m_raw), "exp_date": str(e_raw)},
                    )
                )

        # Normalization metrics
        report.unique_raw_drugs = len(set(raw_drugs))
        report.unique_norm_drugs = len(set(norm_drugs))
        report.unique_raw_mfgs = len(set(raw_mfgs))
        report.unique_norm_mfgs = len(set(norm_mfgs))
        report.unique_raw_batches = len(set(raw_batches))
        report.unique_norm_batches = len(set(norm_batches))

        # Duplicate row checks
        # A. Exact row duplicates across all available aligned keys
        row_keys = [k for k in self.ALL_ALIGNED_KEYS if k in data]
        exact_rows = [
            tuple(str(data[k][i]) if data[k][i] is not None else "" for k in row_keys)
            for i in range(first_len)
        ]
        report.exact_duplicate_rows = first_len - len(set(exact_rows))

        # B. Batch identities: (norm_batch, norm_drug, norm_mfg)
        batch_identities = [
            (norm_batches[i], norm_drugs[i], norm_mfgs[i]) for i in range(first_len)
        ]
        unique_b_identities = set(batch_identities)
        report.unique_batch_identities = len(unique_b_identities)
        report.duplicate_batch_identity_count = first_len - len(unique_b_identities)

        # C. Alert identities: (norm_batch, norm_drug, norm_mfg, source_month, nsq_result)
        alert_identities = [
            (norm_batches[i], norm_drugs[i], norm_mfgs[i], raw_source_months[i], raw_nsq[i])
            for i in range(first_len)
        ]
        unique_a_identities = set(alert_identities)
        report.unique_alert_identities = len(unique_a_identities)
        report.duplicate_alert_identity_count = first_len - len(unique_a_identities)

        # Source month distribution
        month_counter = Counter(raw_source_months)
        report.unique_source_months = len(month_counter)
        report.source_months_distribution = dict(month_counter)

        return report
