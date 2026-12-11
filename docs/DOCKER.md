# Docker

**You do not need Docker to develop AushadhCheck.** Run `./setup.sh` and work natively.

Docker *is* used in production, though: **Render builds `backend/Dockerfile` and
`ml-service/Dockerfile`** for the two deployed services (see [DEPLOY.md](DEPLOY.md)).
The frontend is not containerised in production — Vercel builds it directly.

## What each file is for

| File                     | Used by                                                       |
| ------------------------ | ------------------------------------------------------------- |
| `backend/Dockerfile`     | Render (production) and `docker compose`                      |
| `ml-service/Dockerfile`  | Render (production) and `docker compose`                      |
| `ingestion/Dockerfile`   | `docker compose run --rm ingestion` only — production runs it from GitHub Actions |
| `frontend/Dockerfile`, `frontend/nginx.conf` | `docker compose` only                     |
| `docker-compose.yml`     | the whole stack locally: `docker compose up --build`          |

Both production Dockerfiles bind `${PORT:-<default>}`: Render injects `$PORT` and
fails the deploy with "no open ports detected" if nothing listens on it.

A common middle ground is Postgres and Redis in containers, everything else native:

```bash
docker compose up -d postgres redis
```

## The ml-service image is deliberately slim

It installs `requirements-deploy.txt`, not `requirements.txt`. The full file declares
torch, ultralytics, paddlepaddle, paddleocr and sentence-transformers — roughly 4 GB —
of which only torch is ever imported, and only by the optional LLM engine. A free
container host runs out of disk or build time on the full set.

Consequence: **the deployed ml-service runs `ocr-rules`**, not the LLM hybrid. `/ready`
reports both the engine requested and the one actually running, so this is visible
rather than silent.

## Traps if you install the *full* `requirements.txt`

These apply to a local `pip install -r ml-service/requirements.txt`, not to the image:

- **`paddlepaddle` is pinned to 3.2.2** — 3.3.1 ships no arm64 wheel, so newer versions
  fail on every Apple Silicon Mac.
- **`numpy` is pinned to 2.3.5** — `paddlex` caps it below 2.4, and a newer pin makes pip
  backtrack into an ancient matplotlib sdist that fails with a misleading
  `SafeConfigParser` error.
- **pip's resolver runs out of memory** on that graph inside an 8 GB Docker VM. The
  Dockerfiles use [uv](https://github.com/astral-sh/uv), which resolves it in seconds.
