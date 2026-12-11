# OCR service image. Base pinned by digest (CLAUDE.md §3.10).
#
# Not PaddleOCR and not YOLO, despite what requirements.txt suggests: the reader
# is RapidOCR, which runs PaddleOCR's detection and recognition models in ONNX
# form and ships those weights inside its pip package. So there is no model
# download, no volume to mount, and no first-request stall on a cold container.
FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a

# libgl1 is required because we install the NON-headless opencv-contrib-python,
# which links against libGL. libglib2.0-0 and libgomp1 are needed by the vision
# and OpenMP paths. (Switching to opencv-contrib-python-headless would drop all
# three, but that is a change to make with the test suite green, not mid-deploy.)
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libgl1 libglib2.0-0 libgomp1 curl \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ML_MODEL_DIR=/models

# One inference thread. A container sees every host core but may get a fraction
# of one CPU; ONNX Runtime's default (a thread per core) then thrashes — a 1 s
# local read took 181 s on Render's free tier. Override per host if it has cores.
ENV OCR_THREADS=1 \
    OMP_NUM_THREADS=1

WORKDIR /srv

# uv resolves and installs far faster than pip and, critically, does not exhaust
# memory on this dependency graph (pip's resolver OOMs on an 8GB Docker VM).
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv

# requirements-deploy.txt, not requirements.txt. The development set declares
# torch, ultralytics, paddlepaddle, paddleocr, sentence-transformers, matplotlib
# and structlog — roughly 4 GB that no module under app/ imports. Installing them
# exhausts the disk and build time on a free container host and changes nothing
# about how the service behaves. See the header of requirements-deploy.txt.
COPY requirements-deploy.txt .
RUN uv pip install --system --no-cache -r requirements-deploy.txt

COPY app ./app

# Model weights are NOT baked in — they mount as a volume so a deploy does not
# re-download them (see docker-compose.yml).
RUN useradd --create-home --uid 10002 mluser \
 && mkdir -p /models \
 && chown -R mluser:mluser /srv /models
USER mluser

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD curl -fsS http://localhost:${PORT:-8001}/health || exit 1

# Shell form on purpose: Render (and most container hosts) inject $PORT and
# fail the deploy with "no open ports detected" if nothing binds to it. The
# exec form does not start a shell, so ${PORT} would be passed as a literal
# string. Falls back to 8001 for local `docker run` and compose.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8001}
