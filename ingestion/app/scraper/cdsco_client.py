"""AushadhCheck — Scrape CDSCO NSQ data and produce structured Python dictionaries."""

import csv
import datetime as dt
import json
import re
import time
from typing import Any

import requests

# ---------------------------------------------------------------- config

BASE = "https://cdscoonline.gov.in/CDSCO"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": f"{BASE}/NSQ",
    "X-Requested-With": "XMLHttpRequest",
}
MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]

# Confirmed field mappings
COLUMN_MAP = {
    "drug_name": "str_product_name",
    "batch_number": "str_batch_no",
    "manufacturer": "str_manufactured_by",
    "mfg_date": "dt_manufacturing_date",
    "exp_date": "dt_expiry_date",
    "nsq_result": "str_nsq_result",
    "reporting_lab": "str_reporting_source",
    "reported_by": "str_reported_by_lab_or_state",
}

# ---------------------------------------------------------------- fetch


def get_session() -> requests.Session:
    """Create HTTP session with required browser headers and initial cookies."""
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get(f"{BASE}/NSQ", timeout=15)
    except Exception:
        pass
    return s


def fetch_reporting_years(session: requests.Session) -> list[str]:
    """Fetch list of reporting years published on CDSCO portal."""
    r = session.get(f"{BASE}/reportingYears", params={"tab": "nsq"}, timeout=20)
    r.raise_for_status()
    data = r.json()
    years = data if isinstance(data, list) else data.get("years", data)
    return [str(y) for y in years]


def fetch_month(session: requests.Session, month_param: str) -> list[dict[str, Any]]:
    """Fetch raw alert table records for a specific Month-Year."""
    r = session.get(
        f"{BASE}/filteredNsqDrugTable",
        params={"month": month_param, "source": "All", "tab": "nsq"},
        timeout=25,
    )
    r.raise_for_status()
    return r.json().get("aaData", [])


# ---------------------------------------------------------------- parse


def clean(s: Any) -> str:
    """Clean and collapse whitespace."""
    return re.sub(r"\s+", " ", str(s or "")).strip()


def parse_date(s: Any) -> str:
    """Standardize dates into YYYY-MM-DD."""
    s = clean(s)
    if not s:
        return ""
    for fmt in ("%m/%Y", "%b-%Y", "%B %Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def row_to_record(row: dict[str, Any], month_param: str) -> dict[str, Any] | None:
    """Convert a raw CDSCO row into our canonical dictionary format."""

    def get(field: str) -> str:
        key = COLUMN_MAP.get(field)
        return str(row.get(key, "")) if key else ""

    batch_number = clean(get("batch_number"))
    drug_name = clean(get("drug_name"))
    if not batch_number or not drug_name:
        return None  # unusable row, skip it

    return {
        "drug_name": drug_name,
        "batch_number": batch_number,
        "manufacturer": clean(get("manufacturer")),
        "mfg_date": parse_date(get("mfg_date")),
        "exp_date": parse_date(get("exp_date")),
        "nsq_result": clean(get("nsq_result")),
        "reporting_lab": clean(get("reporting_lab")),
        "reported_by": clean(get("reported_by")),
        "source_month": month_param,
    }


def fetch_live_records(
    limit: int | None = 10,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    """Scrape CDSCO portal and return a list of structured dictionary records."""
    if session is None:
        session = get_session()

    years = fetch_reporting_years(session)
    records: list[dict[str, Any]] = []

    for year in reversed(years):  # newest years first
        for month in reversed(MONTHS):
            month_param = f"{month}-{year}"
            try:
                rows = fetch_month(session, month_param)
            except Exception:
                continue

            if not rows:
                continue

            for row in rows:
                rec = row_to_record(row, month_param)
                if rec:
                    records.append(rec)
                    if limit and len(records) >= limit:
                        return records
            time.sleep(0.2)

    return records


# ---------------------------------------------------------------- main


def main() -> None:
    session = get_session()
    print("Fetching reporting years...")
    years = fetch_reporting_years(session)
    print("Years found:", years)

    all_records = []

    for year in years:
        for month in MONTHS:
            month_param = f"{month}-{year}"
            try:
                rows = fetch_month(session, month_param)
            except Exception as e:
                print(f"  {month_param}: fetch failed ({e})")
                continue

            if not rows:
                continue

            got = 0
            for row in rows:
                rec = row_to_record(row, month_param)
                if rec:
                    all_records.append(rec)
                    got += 1
            print(f"  {month_param}: {got} usable rows")
            time.sleep(0.3)

    columns = {
        "drug_name": [r["drug_name"] for r in all_records],
        "batch_number": [r["batch_number"] for r in all_records],
        "manufacturer": [r["manufacturer"] for r in all_records],
        "mfg_date": [r["mfg_date"] for r in all_records],
        "exp_date": [r["exp_date"] for r in all_records],
        "nsq_result": [r["nsq_result"] for r in all_records],
        "reporting_lab": [r["reporting_lab"] for r in all_records],
        "reported_by": [r["reported_by"] for r in all_records],
        "source_month": [r["source_month"] for r in all_records],
    }

    with open("nsq_data.json", "w", encoding="utf-8") as f:
        json.dump(columns, f, indent=2)

    with open("nsq_data.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns.keys()))
        writer.writeheader()
        for r in all_records:
            writer.writerow(r)

    print(f"\nDone. {len(all_records)} total batch alerts collected.")


if __name__ == "__main__":
    main()
