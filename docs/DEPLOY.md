# Deploying AushadhCheck — Vercel + Supabase + Docker

Written for whoever is standing the deployment up. It assumes the local setup in
the root `README.md` already works.

---

## 1. What runs where

| Tier | Where | Notes |
|---|---|---|
| Frontend (Vite/React) | **Vercel** | Static build. Free HTTPS, which the camera requires. |
| Postgres | **Supabase** | Replaces the `postgres` service in `docker-compose.yml`. |
| `backend` (FastAPI) | **Docker, on a host** | Needs choosing — see below. |
| `ml-service` (OCR) | **Docker, on a host** | The awkward one. ONNX + OpenCV + models. |
| Redis | optional | Only caches explanations. Absent = the "What that means" row is hidden. |

**Docker is not a host.** It packages the two Python services; they still need a
machine. Vercel cannot run them — its serverless functions can't carry the OCR
model weights and OpenCV, and the ml-service needs a warm process, not a cold
start per request. Realistic options:

- **Render** — reads our Dockerfiles directly, free HTTPS, simplest. The free
  tier sleeps after inactivity, and waking the ml-service means reloading OCR
  models. Do not demo off a sleeping free instance.
- **Railway** — same ease, no sleeping on the paid tier.
- **Fly.io** — can sit in the same region as Supabase, which matters because
  every request makes several round trips to the database.
- **EC2** — reuses `docker-compose.prod.yml`, `infra/nginx/`, and
  `infra/deploy/deploy.yml.parked` largely unchanged.

Pick the region closest to Supabase's. Cross-region adds latency to every query,
and the scan path claims a two-second verdict.

---

## 2. Supabase

### Connection string

Supabase offers two, and **the difference matters**:

| | Port | Use |
|---|---|---|
| Direct | 5432 | Migrations, scripts, and the app if connection count allows |
| Transaction pooler | 6543 | Many short-lived connections |

Take the URI from **Project Settings → Database → Connection string → URI**. It
arrives as a libpq URL:

```
postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
```

Paste it into `DATABASE_URL` **unchanged**. `app/config.py` handles the rest:

- `?sslmode=require` is lifted out and translated. asyncpg rejects `sslmode` as
  a keyword argument, and SQLAlchemy forwards unknown query parameters straight
  to the driver — leaving it in fails at startup with a TypeError that names
  asyncpg rather than the URL.
- Port 6543 (or a `pooler.supabase.com` host) disables the statement cache. The
  transaction pooler does not support prepared statements, which asyncpg uses by
  default. Left alone it appears as intermittent `prepared statement
  "__asyncpg_stmt_1__" already exists` under concurrency — it will pass a quiet
  test run and fail in front of an audience.

Covered by `backend/app/tests/test_database_url.py`.

### Schema and data

Run against the **direct** connection (5432), not the pooler — Alembic holds a
session and takes locks.

```bash
cd backend
DATABASE_URL="<direct 5432 URL>" .venv/bin/python -m alembic upgrade head
```

Then load the registry the same way the README's step 5 does locally. Verify:

```bash
curl -s https://<api-host>/batches/stats
```

Expect ~6,364 batch records. **An empty registry makes every scan return
`not_in_registry`**, which looks like a broken app rather than missing data.

Enable encryption at rest and restrict network access (§3.9). Never put the
Supabase password in the frontend — anything `VITE_`-prefixed ships to the
browser.

---

## 3. Backend and ml-service

Environment for the backend container:

```bash
APP_ENV=production
DATABASE_URL=<supabase URL>
JWT_SECRET=<32+ random bytes, NOT the dev one>
ML_SERVICE_URL=http://<ml-service host>:8001

# Cross-site: see §4. Both are required together.
COOKIE_SAMESITE=none
COOKIE_SECURE=true
CORS_ALLOWED_ORIGINS=https://<your-app>.vercel.app

# Optional
REDIS_URL=<redis URL>
OPENROUTER_API_KEY=<key>
```

`APP_ENV=production` also force-enables Secure cookies and should turn `/docs`
off (§3.11).

The ml-service needs no database. It needs CPU and a few hundred MB of RAM for
the ONNX models, and it must be reachable from the backend — internal networking
if the host offers it, rather than exposing 8001 publicly.

Check `https://<ml-host>/ready`, not `/health`. `/health` answers before the
models load, so it reports `ok` on a service that cannot read anything.

---

## 4. The cross-site cookie problem — read this one

This is the failure most likely to cost an afternoon.

Sessions are httpOnly cookies (§3.1). Locally, frontend and API are both
`localhost`, so `SameSite=Strict` works. **On Vercel plus a separate API host
they are different sites**, and a Strict cookie is simply not attached to those
requests. Login returns 200, sets the cookie, and every request afterwards is a
401. Admin, pharmacy, history and alerts all go dark, and nothing in the logs
says "cookie".

Required, on both sides:

1. `COOKIE_SAMESITE=none` **and** `COOKIE_SECURE=true`. Browsers reject
   `SameSite=None` without `Secure`, so setting one alone swaps one silent
   failure for another. The backend now refuses to start on that combination
   rather than letting you discover it in a cookie inspector.
2. HTTPS on the API, not only on Vercel.
3. `CORS_ALLOWED_ORIGINS` naming the Vercel origin exactly — scheme and host, no
   trailing slash. `allow_credentials=True` is already set, and the `*` wildcard
   is invalid with it (§3.7).
4. **Vercel preview deployments get a different URL per commit.** Those origins
   are not in the allowlist, so auth fails on previews while production works.
   Either add a stable alias or test on the production domain.

The alternative that avoids all of this: put the API behind the same domain as
the frontend (a Vercel rewrite, or both behind one reverse proxy). Then the
cookies stay `Strict` and nothing above applies. Worth considering if there is
time.

---

## 5. Vercel

Project settings:

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Build command | `npm run build` |
| Output directory | `dist` |
| Environment | `VITE_API_BASE_URL=https://<api-host>` |

`VITE_API_BASE_URL` is read at [client.ts:11](../frontend/src/api/client.ts:11)
and **baked in at build time** — changing it needs a redeploy, not a restart.

Vite is an SPA, so all routes must serve `index.html` or a refresh on
`/admin/review` 404s. Add `frontend/vercel.json`:

```json
{ "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }] }
```

---

## 6. Before demoing

- [ ] `/batches/stats` reports ~6,364 records
- [ ] Sign in, then **hard-refresh an authenticated page** — this is what catches
      the cookie problem
- [ ] `https://<ml-host>/ready` returns ready, then scan a real photo
- [ ] Camera works on the actual presentation device and browser (needs HTTPS)
- [ ] Seed demo inventory and rehearse the backward channel — see README §5b
- [ ] Rotate any credential that was ever in a local `.env` (§7)
- [ ] Nothing is on a free tier that sleeps

Keep the local Docker path working as a fallback. A venue network failure should
not be the end of the demo (§7).
