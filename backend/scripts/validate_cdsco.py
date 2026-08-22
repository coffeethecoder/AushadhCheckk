"""CLI command to run dry-run validation on CDSCO dataset files without modifying PostgreSQL."""

import argparse
import sys
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.services.dataset_validator import CDSCODatasetValidator  # noqa: E402


def print_report(report) -> None:
    """Format and print the validation summary report."""
    sys.stdout.write("==========================================\n")
    sys.stdout.write("CDSCO DATA VALIDATION\n")
    sys.stdout.write("==========================================\n\n")

    sys.stdout.write(f"File: {report.file_path}\n\n")

    sys.stdout.write("Records:\n")
    sys.stdout.write(f"  Total: {report.total_records}\n\n")

    sys.stdout.write("Structure:\n")
    sys.stdout.write(f"  Valid JSON: {report.is_valid_json}\n")
    sys.stdout.write(f"  List lengths consistent: {report.list_lengths_consistent}\n")
    if report.list_lengths:
        for k, v in report.list_lengths.items():
            sys.stdout.write(f"    - {k}: {v}\n")
    sys.stdout.write("\n")

    sys.stdout.write("Required fields:\n")
    sys.stdout.write(f"  Missing drug_name: {report.missing_drug_name}\n")
    sys.stdout.write(f"  Missing batch_number: {report.missing_batch_number}\n")
    sys.stdout.write(f"  Missing manufacturer: {report.missing_manufacturer}\n")
    sys.stdout.write(f"  Missing nsq_result: {report.missing_nsq_result}\n\n")

    sys.stdout.write("Dates:\n")
    sys.stdout.write(f"  Missing mfg_date: {report.missing_mfg_date}\n")
    sys.stdout.write(f"  Missing exp_date: {report.missing_exp_date}\n")
    sys.stdout.write(f"  Invalid mfg_dates: {report.invalid_mfg_dates}\n")
    sys.stdout.write(f"  Invalid exp_dates: {report.invalid_exp_dates}\n")
    sys.stdout.write(f"  Expiry before manufacturing: {report.expiry_before_mfg}\n\n")

    sys.stdout.write("Normalization:\n")
    sys.stdout.write(
        f"  Unique medicines: {report.unique_norm_drugs} (raw: {report.unique_raw_drugs})\n"
    )
    sys.stdout.write(
        f"  Unique manufacturers: {report.unique_norm_mfgs} (raw: {report.unique_raw_mfgs})\n"
    )
    sys.stdout.write(
        f"  Unique batches: {report.unique_norm_batches} (raw: {report.unique_raw_batches})\n\n"
    )

    sys.stdout.write("Duplicates:\n")
    sys.stdout.write(f"  Exact duplicate rows: {report.exact_duplicate_rows}\n")
    sys.stdout.write(
        f"  Duplicate normalized batch identities: {report.duplicate_batch_identity_count}\n"
    )
    sys.stdout.write(f"  Potential duplicate alerts: {report.duplicate_alert_identity_count}\n\n")

    if report.critical_errors:
        sys.stdout.write("Critical Errors:\n")
        for err in report.critical_errors:
            sys.stdout.write(f"  - {err}\n")
        sys.stdout.write("\n")

    if report.sample_issues:
        sys.stdout.write("Sample Issues (First 10):\n")
        for issue in report.sample_issues[:10]:
            sys.stdout.write(
                f"  - [Index {issue.index}] {issue.category}: {issue.description} ({issue.raw_values})\n"
            )
        sys.stdout.write("\n")

    sys.stdout.write(f"STATUS: {report.status}\n")
    sys.stdout.write("==========================================\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="CDSCO Dataset Dry-Run Validator")
    parser.add_argument(
        "--file",
        type=str,
        default=str(backend_dir / "data" / "cdsco" / "nsq_data.json"),
        help="Path to CDSCO JSON dataset file",
    )
    args = parser.parse_args()

    validator = CDSCODatasetValidator()
    report = validator.validate_file(args.file)
    print_report(report)

    return 0 if report.status in ("PASS", "REVIEW REQUIRED") else 1


if __name__ == "__main__":
    sys.exit(main())
