# Isolated ingestion worker. Parses untrusted government PDFs, so it runs apart
# from the API process with its own limits (CLAUDE.md §3.5).
FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    INGEST_RAW_DIR=/app/raw

WORKDIR /srv

# uv resolves and installs far faster than pip and, critically, does not exhaust
# memory on this dependency graph (pip's resolver OOMs on an 8GB Docker VM).
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv

COPY requirements.txt .
RUN uv pip install --system --no-cache -r requirements.txt

COPY app ./app

RUN useradd --create-home --uid 10003 ingest \
 && mkdir -p /app/raw \
 && chown -R ingest:ingest /srv /app/raw
USER ingest

# Not a server. Invoked by the cron workflow / compose profile.
CMD ["python", "-m", "app.main"]
