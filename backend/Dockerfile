# Base image pinned by digest (CLAUDE.md §3.10). Update deliberately, not by drift.
FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a

# libmagic is required by python-magic for magic-byte upload validation (§3.4).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libmagic1 curl \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

# uv resolves and installs far faster than pip and, critically, does not exhaust
# memory on this dependency graph (pip's resolver OOMs on an 8GB Docker VM).
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv

COPY requirements.txt .
RUN uv pip install --system --no-cache -r requirements.txt

COPY app ./app

# Migrations and the seed/ingest CLIs ship with the image. Without them
# `docker compose exec backend alembic upgrade head` fails, and the container
# comes up against a database with no tables — which looks exactly like a
# credentials problem and sends people hunting in the wrong place.
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts
COPY data ./data

# Containers run as non-root (CLAUDE.md §3.10).
RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /var/lib/aushadhcheck/uploads \
 && chown -R appuser:appuser /srv /var/lib/aushadhcheck
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:${PORT:-8000}/health || exit 1

# Shell form on purpose: Render (and most container hosts) inject $PORT and
# fail the deploy with "no open ports detected" if nothing binds to it. The
# exec form does not start a shell, so ${PORT} would be passed as a literal
# string. Falls back to 8000 for local `docker run` and compose.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
