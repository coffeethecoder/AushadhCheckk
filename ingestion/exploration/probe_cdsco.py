"""
AushadhCheck — probe script. RUN THIS FIRST, before ingest_cdsco.py.

All it does: logs in for a session (cookies), hits the CDSCO portal for ONE
month, saves the raw JSON to disk, and prints out what the data actually
looks like -- so we write the real parser against real structure instead
of guessing column order.

Usage:
    pip install requests
    python probe_cdsco.py

Then open sample_response.json and look at the printed summary below it.
Tell me (or paste here) what you see and I'll fill in COLUMN_MAP in
ingest_cdsco.py to match exactly.
"""

import json

import requests

BASE = "https://cdscoonline.gov.in/CDSCO"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": f"{BASE}/NSQ",
    "X-Requested-With": "XMLHttpRequest",
}

MONTH_TO_PROBE = "Jan-2024"  # change this to poke at a different month


def get_session():
    """
    A lot of these government DataTables endpoints only return real JSON if
    you've first visited the normal page and picked up a session cookie --
    hitting the AJAX URL cold often just returns an HTML login/error page.
    So: visit the page first, THEN hit the data endpoint, using the same
    session (same cookies) both times.
    """
    s = requests.Session()
    s.headers.update(HEADERS)
    r = s.get(f"{BASE}/NSQ", timeout=30)
    print("Landing page status:", r.status_code)
    return s


def show(label, resp):
    print(f"\n--- {label} ---")
    print("Status code:", resp.status_code)
    print("URL hit:", resp.url)
    print("Content-Type:", resp.headers.get("Content-Type"))
    try:
        data = resp.json()
        return data
    except Exception as e:
        print("Could NOT parse as JSON:", e)
        print("First 500 chars of response body:")
        print(resp.text[:500])
        return None


def main():
    session = get_session()

    # 1) reportingYears -- what years can we even ask for?
    resp = session.get(f"{BASE}/reportingYears", params={"tab": "nsq"}, timeout=30)
    years_data = show("reportingYears", resp)
    if years_data is not None:
        print("Parsed reportingYears:", years_data)
        print("Type:", type(years_data))

    # 2) filteredNsqDrugTable -- the actual alert rows for one month
    resp = session.get(
        f"{BASE}/filteredNsqDrugTable",
        params={"month": MONTH_TO_PROBE, "source": "All", "tab": "nsq"},
        timeout=30,
    )
    data = show(f"filteredNsqDrugTable ({MONTH_TO_PROBE})", resp)
    if data is None:
        print(
            "\nNo JSON came back -- the session/cookie trick above probably "
            "isn't enough for this endpoint. Open the Network tab in your "
            "browser's devtools, refresh the NSQ page, click on the request "
            "to filteredNsqDrugTable, and check 'Request Headers' + "
            "'Cookies' for anything else being sent (e.g. a CSRF token)."
        )
        return

    with open("sample_response.json", "w") as f:
        json.dump(data, f, indent=2)
    print("\nSaved full response -> sample_response.json (open it and look through it)")

    print("\nTop-level keys:", list(data.keys()) if isinstance(data, dict) else type(data))

    rows = data.get("aaData", []) if isinstance(data, dict) else []
    print(f"aaData has {len(rows)} rows")

    if rows:
        print("\nFirst row, raw:")
        print(rows[0])
        print("\nType of a row:", type(rows[0]).__name__)
        if isinstance(rows[0], dict):
            print("Keys in a row:", list(rows[0].keys()))
        elif isinstance(rows[0], list):
            print(f"Row has {len(rows[0])} columns, indexes 0..{len(rows[0]) - 1}:")
            for i, cell in enumerate(rows[0]):
                print(f"  [{i}] {cell!r}")
    else:
        print(
            "No rows for this month -- try a different MONTH_TO_PROBE "
            "(e.g. a month you know had alerts, going by the CDSCO site)."
        )


if __name__ == "__main__":
    main()
