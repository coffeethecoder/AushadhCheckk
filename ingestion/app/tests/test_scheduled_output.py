"""Regression tests for the scheduled CDSCO feed export."""

import json

from app.scraper.cdsco_client import write_records


def test_write_records_creates_loader_compatible_exports(tmp_path):
    records = [
        {
            "drug_name": "Example 500mg",
            "batch_number": "B-123",
            "manufacturer": "Example Pharma",
            "mfg_date": "2025-01-01",
            "exp_date": "2027-01-01",
            "nsq_result": "Failed assay",
            "reporting_lab": "CDSCO lab",
            "reported_by": "State lab",
            "source_month": "Jan-2025",
        }
    ]

    write_records(records, str(tmp_path))

    payload = json.loads((tmp_path / "nsq_data.json").read_text(encoding="utf-8"))
    assert payload["batch_number"] == ["B-123"]
    assert payload["source_month"] == ["Jan-2025"]
    assert (
        (tmp_path / "nsq_data.csv")
        .read_text(encoding="utf-8")
        .splitlines()[1]
        .startswith("Example 500mg,B-123")
    )
