# Legacy PDF parser — deprioritized

The original plan (see `docs/AushadhCheck_Work_Breakdown.md` §2) was to scrape and
parse CDSCO's monthly NSQ alert PDFs with PyMuPDF/pdfplumber.

That's not what ships. `cdscoonline.gov.in/CDSCO/filteredNsqDrugTable` returns clean
JSON covering Jan-2019 to present via a simple session + GET (see
`ingestion/exploration/probe_cdsco.py` for how that was confirmed). PDF parsing is
unnecessary for the current ingestion window and is not maintained.

Kept here in case a future need requires alerts published only as PDF (e.g. state
drug control PDFs, or CDSCO data before 2019).