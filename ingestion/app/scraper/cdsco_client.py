"""
AushadhCheck — scrape CDSCO NSQ data and hand it off as simple lists.

You do NOT need to touch the database.
All this script does:
  1. Fetches every NSQ alert from cdscoonline.gov.in
  2. Builds one list per column   e.g. brand_name -> [all brand names],
                                        batch_number -> [all batch numbers]
  3. Saves everything to nsq_data.json and nsq_data.csv

The lists all stay in the same order, so item #5 in every list is about the
same medicine. That's all that needs to be loaded into the tables.

BEFORE RUNNING FOR REAL: run probe_cdsco.py first (already have it) and
check sample_response.json to confirm COLUMN_MAP below is right. Guessing
column order = wrong medicine name attached to wrong batch number, silently.

Setup:
    pip install requests
    python collect_data.py
"""

import re
import csv
import json
import time
import datetime as dt

import requests

# ---------------------------------------------------------------- config

BASE = "https://cdscoonline.gov.in/CDSCO"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": f"{BASE}/NSQ",
    "X-Requested-With": "XMLHttpRequest",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Confirmed from probe_cdsco.py -- rows come back as dicts, so this just
# maps OUR field name -> THEIR key name. Real keys, verified from
# sample_response.json (not a guess anymore).
COLUMN_MAP = {
    "drug_name":       "str_product_name",
    "batch_number":    "str_batch_no",
    "manufacturer":    "str_manufactured_by",
    "mfg_date":        "dt_manufacturing_date",
    "exp_date":        "dt_expiry_date",
    "nsq_result":      "str_nsq_result",
    "reporting_lab":   "str_reporting_source",
    "reported_by":     "str_reported_by_lab_or_state",
}

# ---------------------------------------------------------------- fetch

def get_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    s.get(f"{BASE}/NSQ", timeout=30)  # picks up session cookies
    return s


def fetch_reporting_years(session):
    r = session.get(f"{BASE}/reportingYears", params={"tab": "nsq"}, timeout=30)
    r.raise_for_status()
    data = r.json()
    years = data if isinstance(data, list) else data.get("years", data)
    return [str(y) for y in years]


def fetch_month(session, month_param):
    r = session.get(
        f"{BASE}/filteredNsqDrugTable",
        params={"month": month_param, "source": "All", "tab": "nsq"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json().get("aaData", [])

# ---------------------------------------------------------------- parse

def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def parse_date(s):
    s = clean(s)
    if not s:
        return ""
    for fmt in ("%m/%Y", "%b-%Y", "%B %Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""  # couldn't read it -- leave blank, never guess


def row_to_record(row, month_param):
    def get(field):
        key = COLUMN_MAP.get(field)
        return row.get(key, "") if key else ""

    batch_number = clean(get("batch_number"))
    drug_name = clean(get("drug_name"))
    if not batch_number or not drug_name:
        return None  # unusable row, skip it

    return {
        "drug_name":     drug_name,
        "batch_number":  batch_number,
        "manufacturer":  clean(get("manufacturer")),
        "mfg_date":      parse_date(get("mfg_date")),
        "exp_date":      parse_date(get("exp_date")),
        "nsq_result":    clean(get("nsq_result")),
        "reporting_lab": clean(get("reporting_lab")),
        "reported_by":   clean(get("reported_by")),
        "source_month":  month_param,
    }

# ---------------------------------------------------------------- main

def main():
    session = get_session()
    print("Fetching reporting years...")
    years = fetch_reporting_years(session)
    print("Years found:", years)

    all_records = []  # one dict per medicine batch, in order

    for year in years:
        for month in MONTHS:
            month_param = f"{month}-{year}"
            try:
                rows = fetch_month(session, month_param)
            except Exception as e:
                print(f"  {month_param}: fetch failed ({e})")
                continue

            if not rows:
                continue  # no alerts that month -- normal, not an error

            got = 0
            for row in rows:
                rec = row_to_record(row, month_param)
                if rec:
                    all_records.append(rec)
                    got += 1
            print(f"  {month_param}: {got} usable rows")
            time.sleep(0.3)  # go easy on a government server

    # ---- turn the list of row-dicts into one list PER COLUMN
    # (this is exactly the "brand_name -> list, batch_number -> list" format)
    columns = {
        "drug_name":     [r["drug_name"] for r in all_records],
        "batch_number":  [r["batch_number"] for r in all_records],
        "manufacturer":  [r["manufacturer"] for r in all_records],
        "mfg_date":      [r["mfg_date"] for r in all_records],
        "exp_date":      [r["exp_date"] for r in all_records],
        "nsq_result":    [r["nsq_result"] for r in all_records],
        "reporting_lab": [r["reporting_lab"] for r in all_records],
        "reported_by":   [r["reported_by"] for r in all_records],
        "source_month":  [r["source_month"] for r in all_records],
    }

    with open("nsq_data.json", "w") as f:
        json.dump(columns, f, indent=2)

    with open("nsq_data.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns.keys()))
        writer.writeheader()
        for r in all_records:
            writer.writerow(r)

    print(f"\nDone. {len(all_records)} total batch alerts collected.")
    print("Saved -> nsq_data.json  (column-lists, same order, for your teammate)")
    print("Saved -> nsq_data.csv   (open this in Excel/Sheets to eyeball it)")


if __name__ == "__main__":
    main()
