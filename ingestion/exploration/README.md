# Exploration scripts

`probe_cdsco.py` — confirms the CDSCO NSQ portal's session/cookie handling and dumps
one month's raw JSON response so the real field keys could be read off directly,
instead of guessed. Not part of the running pipeline; kept for provenance of
`COLUMN_MAP` in `ingestion/app/scraper/cdsco_client.py`.