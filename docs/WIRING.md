# Getting the whole thing running, and proving it works

For a teammate who has cloned the repo and wants every API connection working —
not "the server starts", but *every endpoint answering correctly*.

The root [README](../README.md) covers general setup. This document is only
about the wiring: what connects to what, how to bring it up, and how to prove it
end to end in about a minute.

---

## The short version

```bash
./setup.sh                                    # both virtualenvs + npm install
createdb aushadhcheck && createdb aushadhcheck_test
cp backend/.env.example backend/.env          # then edit DATABASE_URL for your machine
cd backend && .venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/seed_cdsco.py --commit
.venv/bin/python scripts/verify_wiring.py     # ← proves it
```

That last command drives the real app in-process and exercises every endpoint.
Expect **39 passed, 0 failed**. Skips are fine — see below.

---

## What actually has to be running

| Piece | Needed for | If it is missing |
|---|---|---|
| **PostgreSQL** | everything | nothing works — this is the only hard dependency |
| **Backend** (`:8000`) | everything | — |
| **Frontend** (`:5173`) | the UI | API still testable without it |
| **Redis** (`:6379`) | shared rate limits, State B cache | app runs fine, just slower. Optional by design |
| **ML service** (`:8001`) | photo scanning (OCR) | `/scan/image` returns 503; manual entry still works |
| **OpenRouter key** | plain-language explanation of a finding | the recalled screen shows CDSCO's wording without a gloss |

**Only Postgres is required.** The other four are features that degrade rather
than break, and the app is built and tested that way — the whole test suite runs
green with and without Redis.

---

## Step by step

### 1. Dependencies

```bash
./setup.sh
```

Creates `backend/.venv`, `ml-service/.venv`, `ingestion/.venv` and runs
`npm install`. To check the backend afterwards:

```bash
cd backend && .venv/bin/python -c "import fastapi, sqlalchemy, redis, argon2; print('ok')"
```

**macOS/Linux:** `python-magic` needs the native libmagic library, which pip
cannot install. Without it, uploads fall back to Pillow's header sniffing — the
magic-byte check still happens, so this is a degradation and not a hole.

```bash
brew install libmagic          # macOS
sudo apt install libmagic1     # Debian/Ubuntu
```

**Windows:** `python-magic-bin` from `requirements.txt` bundles it; nothing else
to do. It is correctly absent on macOS/Linux — the requirement carries a
platform marker.

### 2. Databases

```bash
createdb aushadhcheck
createdb aushadhcheck_test     # the suite refuses to run against the dev DB
```

### 3. Configuration

```bash
cp backend/.env.example backend/.env
```

Then edit `DATABASE_URL` for your machine — that file exists precisely because
the root `.env` points at the Docker service hostname `postgres`, which only
resolves inside Docker. `backend/.env` overrides the root and is gitignored, so
your settings never reach the repository.

Generate a signing key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 4. Schema and registry data

```bash
cd backend
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/seed_cdsco.py --commit
```

The second command loads real CDSCO data from `backend/data/cdsco/nsq_data.json`
and takes a minute or two. **The registry is not in git** — everyone seeds their
own, and because it comes from one source file everyone ends up with the same
6,300-odd records. Without this step the API works but every scan returns
`no_alert_on_record`, which looks like a bug and is not.

### 5. Run it

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload      # :8000
npm run dev --prefix frontend                              # :5173
```

Optional extras:

```bash
docker compose up -d redis                                 # then set REDIS_URL in backend/.env
cd ml-service && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001
```

On Windows, use `.venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001`.
The ML service must be running for the camera/upload path; `/scan/manual` does not need it.

---

## Proving it works

```bash
cd backend && .venv/bin/python scripts/verify_wiring.py
```

It creates three temporary accounts, exercises every endpoint as guest, patient,
pharmacist and admin, then deletes everything it made. It touches the registry
not at all, and reports how many accounts it cleaned up so you can see it left
nothing behind.

```
Infrastructure
  PASS  GET /health (liveness)
  PASS  GET /ready (readiness)          database up
  SKIP  Redis cache                     status: disabled
  SKIP  ML service (OCR)                status: down

Registry (public)
  PASS  GET /batches/stats              6,364 batch records
  PASS  GET /batches/{id}               record carries its source (I7)
  ...
----------------------------------------------------------------
  39 passed   0 failed   2 skipped
  cleanup: 4 temporary accounts removed, 0 left behind
```

**`SKIP` is not a failure.** It means a feature is switched off: no Redis
configured, no ML service running, no OpenRouter key. Those are supported states.
`FAIL` is the only thing to chase.

The script checks behaviour, not just status codes — that a guest scan is not
enrolled, that another user's scan is a 404 rather than a 403, that a patient is
blocked from the pharmacy routes, that the data export contains no password or
token digests, and that free text sent to `/explain` is refused.

### The health endpoints

```bash
curl localhost:8000/health    # liveness — is the process up?
curl localhost:8000/ready     # readiness — can it serve? names every dependency
```

`/ready` is the fastest way to see what is connected:

```json
{ "ready": true,
  "database":  { "status": "up",       "required": true  },
  "mlService": { "status": "down",     "required": false },
  "cache":     { "status": "disabled", "required": false } }
```

`disabled` means no `REDIS_URL` is set; `down` means one is set but unreachable —
usually the Docker hostname problem described in `backend/.env.example`.

### The test suite

```bash
cd backend && .venv/bin/pytest -q          # 213 tests
cd frontend && npm run typecheck && npm run lint && npm run test && npm run build
```

---

## What is wired

Every endpoint the frontend calls resolves to a live route — 38 calls, 38 routes.
No page renders fixture data.

| Area | Endpoints |
|---|---|
| **Auth** | register, login, logout, refresh, me, forgot/reset password, change password |
| **Scanning** | `/scan/image` (OCR), `/scan/verify`, `/scan/manual`, history, summary, one scan, delete |
| **Registry** (public) | stats, recent, search, facets, coverage, one record, manufacturer/drug profiles |
| **Backward channel** | `/alerts`, unread count, read, dismiss, `/scan/{id}/monitor` |
| **Pharmacist** | inventory CRUD, `/inventory/check`, bulk-check, bulk import, pharmacy summary, relevant alerts |
| **Account (DPDP)** | `/account/export`, `DELETE /account` |
| **Admin** | stats, review queue, approve/reject, audit trail, reports triage |
| **Other** | `POST /reports`, `POST /explain`, `/health`, `/ready` |

**Not wired, and known:** packaging analysis (Zone 4) needs the ML anomaly
models, which are not written. `/admin/registry` is read-only — creating or
editing a registry record needs endpoints that write an audit record and keep
the link to the source document, and those do not exist yet.

---

## When it does not work

| Symptom | Cause | Fix |
|---|---|---|
| `Could not establish initial connection to PostgreSQL` | `DATABASE_URL` points at the Docker hostname | use `localhost` in `backend/.env` |
| Every scan says `no_alert_on_record` | registry not seeded | `scripts/seed_cdsco.py --commit` |
| `Refusing to run tests against database 'aushadhcheck'` | test DB missing | `createdb aushadhcheck_test` |
| `/ready` shows `cache: down` | `REDIS_URL` set to the Docker hostname | `redis://localhost:6379/0`, and `docker compose up -d redis` |
| `/scan/image` returns 503 | ML service not running | start it, or use manual entry |
| "Could not reach the server" on Windows | uvicorn binds IPv4, browser resolves `localhost` to IPv6 | use `127.0.0.1` in **both** the browser and `VITE_API_BASE_URL` |
| Camera does nothing on a phone | `getUserMedia` needs HTTPS; `localhost` is exempt but a LAN IP is not | test the camera on the laptop, or deploy behind TLS |

---

## Working with mock data

`VITE_USE_MOCKS=true` makes the frontend answer its own API calls from
`src/mocks/data.ts` — useful for UI work with no backend running. A banner
appears so nobody mistakes it for real data.

**Turn it off before demoing or screenshotting anything.** The wiring above is
real; mock mode hides whether it is.
