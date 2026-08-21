# Docker — parked

**You do not need Docker to develop AushadhCheck.** Run `./setup.sh` and work natively.

The container setup is written and mostly verified, but it is **not** part of the daily
loop right now. It exists because §1 requires it for EC2 deployment. Nothing in
`setup.sh` or CI touches it.

Files involved: `docker-compose.yml`, `docker-compose.prod.yml`, the four `Dockerfile`s,
`frontend/nginx.conf` (SPA serving), `infra/nginx/nginx.conf` (edge proxy, TLS, headers).

## Verified state

| Image      | Status                                                             |
| ---------- | ------------------------------------------------------------------ |
| backend    | builds clean                                                       |
| ingestion  | builds clean                                                       |
| frontend   | builds clean                                                       |
| ml-service | dependencies resolve on amd64 + arm64; full build not yet completed |
| postgres   | starts fine — the Mongo kernel problem is gone                      |

## Three traps already hit — read before reviving this

### 1. RESOLVED — the database container works again

This section used to record that MongoDB refuses to start on Docker Desktop's kernel 7.x
([SERVER-121912](https://jira.mongodb.org/browse/SERVER-121912)). The project moved to
**PostgreSQL** on 2026-08-21 and that blocker is gone — `postgres:17-alpine` starts
normally.

This means containerised local development is viable again if you want it:

```bash
docker compose up -d postgres redis
```

Running just those two and keeping the app services native is a good middle ground.

### 2. `paddlepaddle` has no arm64 wheel on recent versions

3.3.1 ships x86_64 only, so `docker compose build ml-service` fails on every Apple
Silicon Mac. Pinned to **3.2.2**, which covers manylinux x86_64, manylinux aarch64, and
macOS arm64. Check both architectures before bumping.

### 3. `paddlex` caps `numpy < 2.4`

Pinning a newer numpy makes pip backtrack until it tries an ancient matplotlib sdist,
which fails on Python 3.12 with a misleading `SafeConfigParser` error. numpy is pinned to
2.3.5 and matplotlib is pinned explicitly to stop the backtracking.

Related: pip's resolver **OOMs** on the ml-service graph inside an 8 GB Docker VM. All
three Python images use [uv](https://github.com/astral-sh/uv) instead, which resolves the
same 130-package graph in seconds.

## Known inefficiency, not yet fixed

`torch` on Linux pulls roughly 3 GB of NVIDIA CUDA libraries that are useless on a Mac and
on a CPU-only EC2 instance. Whoever owns L3 should install torch from the CPU-only index:

```
--extra-index-url https://download.pytorch.org/whl/cpu
```

That roughly halves the ml-service image.

## Reviving it

1. Switch torch to the CPU-only index.
2. Re-add the `docker` and `docker-ml` build jobs to `.github/workflows/ci.yml` — the
   note at the bottom of that file marks where they were.
3. Fill in the real hostname in `infra/nginx/nginx.conf` and issue the certificate.
   `getUserMedia` needs HTTPS, so this is required before any camera demo.

```bash
docker compose up --build
```
