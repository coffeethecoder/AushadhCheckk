# Heavy image: PaddleOCR, torch, opencv. Base pinned by digest (CLAUDE.md §3.10).
FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a

# libgl1 is required because paddlex hard-pins the NON-headless
# opencv-contrib-python, which links against libGL. libglib2.0-0 and libgomp1 are
# needed by the vision and OpenMP paths. See the note in requirements.txt.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libgl1 libglib2.0-0 libgomp1 curl \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ML_MODEL_DIR=/models

WORKDIR /srv

# uv resolves and installs far faster than pip and, critically, does not exhaust
# memory on this dependency graph (pip's resolver OOMs on an 8GB Docker VM).
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv

COPY requirements.txt .
RUN uv pip install --system --no-cache -r requirements.txt

COPY app ./app

# Model weights are NOT baked in — they mount as a volume so a deploy does not
# re-download them (see docker-compose.yml).
RUN useradd --create-home --uid 10002 mluser \
 && mkdir -p /models \
 && chown -R mluser:mluser /srv /models
USER mluser

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD curl -fsS http://localhost:8001/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
