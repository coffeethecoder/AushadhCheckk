/**
 * Dev-only mock API.
 *
 * Intercepts `fetch` for requests aimed at VITE_API_BASE_URL and answers them
 * from src/mocks/data.ts. Everything else passes through untouched.
 *
 * Why not MSW: MSW routes through a Service Worker, and Service Worker
 * registration is blocked in some embedded/preview browsers. This is a few
 * dozen lines, needs no worker script, and works everywhere. Requests still go
 * through the real API client and produce real Response objects, so loading,
 * error and offline states behave normally.
 *
 * DEV ONLY — imported behind an `import.meta.env.DEV && VITE_USE_MOCKS` guard in
 * main.tsx, so this module is absent from production builds.
 *
 * Mock auth actually works: sign in with any password; the role comes from the
 * email (`pharmacist@…`, `admin@…`, otherwise patient). The session is a plain
 * readable cookie so it survives a reload — nothing like the real thing, which
 * is httpOnly, Secure, SameSite=Strict and server-side revocable (§3.1).
 */
import type { Role } from '../api/types';
import {
  ALL_RECORDS,
  COVERAGE,
  AUDIT_TRAIL,
  INVENTORY,
  REVIEW_QUEUE,
  PHARMACY_SUMMARY,
  RELEVANT_ALERTS,
  FACETS,
  RECENT_ALERTS,
  REGISTRY_STATS,
  SCANS,
  SCAN_HISTORY,
  SCAN_SUMMARY,
  USER_ALERTS,
  mockUser,
  userOverrides,
} from './data';

const BASE = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(/\/$/, '');

/** Realistic-ish latency so skeletons and pending states are actually visible. */
const NETWORK_MS = 400;

const SESSION_COOKIE = 'mock_session';

function readSessionRole(): Role | null {
  const match = document.cookie.match(/(?:^|;\s*)mock_session=(patient|pharmacist|admin)/);
  const found = match?.[1];
  return found === 'patient' || found === 'pharmacist' || found === 'admin' ? found : null;
}

function writeSession(role: Role | null): void {
  document.cookie =
    role === null
      ? `${SESSION_COOKIE}=; path=/; max-age=0`
      : `${SESSION_COOKIE}=${role}; path=/; max-age=86400`;
}

function roleFromEmail(email: string): Role {
  const value = email.toLowerCase();
  if (value.startsWith('pharmacist')) return 'pharmacist';
  if (value.startsWith('admin')) return 'admin';
  return 'patient';
}

interface Ctx {
  params: string[];
  query: URLSearchParams;
  body: Record<string, unknown>;
}

type Handler = (ctx: Ctx) => { status?: number; body?: unknown };

interface Route {
  method: string;
  pattern: RegExp;
  handler: Handler;
}

const unauthenticated = { status: 401, body: { detail: 'Not authenticated' } };
const forbidden = { status: 403, body: { detail: 'Not permitted', code: 'forbidden' } };

/** Mutable copy, so approve/reject visibly change the queue in mock mode. */
const reviewQueue = REVIEW_QUEUE.map((item) => ({ ...item }));

function reviewQueuePage() {
  return {
    results: reviewQueue,
    total: reviewQueue.length,
    page: 1,
    limit: 50,
    pendingTotal: reviewQueue.filter((item) => item.status === 'pending').length,
  };
}

function decideReviewItem(id: string, status: 'approved' | 'rejected', reason?: string) {
  const item = reviewQueue.find((row) => row.id === id);
  if (!item) return { detail: 'Queue item not found', code: 'not_found' };
  item.status = status;
  item.rejectReason = reason ?? null;
  item.resolvedVia = status === 'approved' ? 'approved' : 'rejected';
  item.committedAlertId = status === 'approved' ? 'b-1' : null;
  return item;
}

/** Scans "deleted" this session. Resets on reload — it is a mock. */
const deleted = new Set<string>();

/**
 * Batch number decides the verdict, so every state is reachable by typing:
 *   AMX5678   -> State A (published alert)
 *   XQ-99     -> State C (not matched)
 *   VD3-7781  -> State B, manufacturer with zero alerts
 *   anything else -> State B, manufacturer with history
 */
function resultForBatch(batchNumber: string) {
  const normalised = batchNumber.trim().toUpperCase();
  if (normalised === 'AMX5678') return SCANS['scan-recalled'];
  if (normalised === 'XQ-99') return SCANS['scan-unmatched'];
  if (normalised === 'VD3-7781') return SCANS['scan-no-alert-2'];
  const base = SCANS['scan-no-alert'];
  return base ? { ...base, batchNumber: normalised || base.batchNumber } : base;
}

const routes: Route[] = [
  // ---- auth ---------------------------------------------------------------
  {
    method: 'GET',
    pattern: /^\/auth\/me$/,
    handler: () => {
      const role = readSessionRole();
      // A 401 here is the normal guest case, not an error.
      return role ? { body: mockUser(role) } : unauthenticated;
    },
  },
  {
    method: 'POST',
    pattern: /^\/auth\/login$/,
    handler: ({ body }) => {
      const email = typeof body.email === 'string' ? body.email : '';
      const password = typeof body.password === 'string' ? body.password : '';
      if (!email || !password) {
        // Generic message — never reveal whether the account exists (§3.1).
        return { status: 401, body: { detail: 'Invalid email or password' } };
      }
      const role = roleFromEmail(email);
      writeSession(role);
      return { body: mockUser(role) };
    },
  },
  {
    method: 'POST',
    pattern: /^\/auth\/register$/,
    handler: ({ body }) => {
      // The real server never accepts `role` from client input (§3.2). The mock
      // only honours patient/pharmacist, never admin — deliberately, so the UI
      // cannot come to depend on self-service admin.
      const role: Role = body.role === 'pharmacist' ? 'pharmacist' : 'patient';
      writeSession(role);
      return { status: 201, body: mockUser(role) };
    },
  },
  {
    method: 'PATCH',
    pattern: /^\/auth\/me$/,
    handler: ({ body }) => {
      const role = readSessionRole();
      if (!role) return unauthenticated;
      // Note what is NOT accepted: role, email, id. The real server must reject
      // a role change from client input outright (CLAUDE.md §3.2).
      const patch: Record<string, unknown> = {};
      for (const key of ['name', 'language', 'notifications', 'pharmacy']) {
        if (body[key] !== undefined) patch[key] = body[key];
      }
      userOverrides[role] = { ...userOverrides[role], ...patch };
      return { body: mockUser(role) };
    },
  },
  {
    method: 'POST',
    pattern: /^\/auth\/change-password$/,
    handler: ({ body }) => {
      if (!readSessionRole()) return unauthenticated;
      const next = typeof body.newPassword === 'string' ? body.newPassword : '';
      const current = typeof body.currentPassword === 'string' ? body.currentPassword : '';
      if (!current) return { status: 401, body: { detail: 'Current password is incorrect.' } };
      if (next.length < 12) return { status: 422, body: { detail: 'Password is too short.' } };
      return { status: 204 };
    },
  },
  {
    method: 'POST',
    pattern: /^\/auth\/forgot-password$/,
    // ALWAYS 204, whatever the address. Responding differently for a known
    // email is an account-enumeration oracle (§3.1).
    handler: () => ({ status: 204 }),
  },
  {
    method: 'POST',
    pattern: /^\/auth\/reset-password$/,
    handler: ({ body }) => {
      const token = typeof body.token === 'string' ? body.token : '';
      const password = typeof body.password === 'string' ? body.password : '';
      // `expired-token` lets the expiry path be exercised in the UI.
      if (!token || token === 'expired-token') {
        return { status: 400, body: { detail: 'This reset link is no longer valid.' } };
      }
      if (password.length < 12) return { status: 422, body: { detail: 'Password is too short.' } };
      return { status: 204 };
    },
  },
  {
    method: 'GET',
    pattern: /^\/account\/export$/,
    handler: () => {
      const role = readSessionRole();
      if (!role) return unauthenticated;
      return {
        body: {
          exportedAt: new Date().toISOString(),
          profile: mockUser(role),
          scans: SCAN_HISTORY,
          alerts: USER_ALERTS,
        },
      };
    },
  },
  {
    method: 'DELETE',
    pattern: /^\/account$/,
    handler: ({ body }) => {
      if (!readSessionRole()) return unauthenticated;
      if (typeof body.password !== 'string' || body.password === '') {
        return { status: 401, body: { detail: 'Password is required.' } };
      }
      writeSession(null);
      return { status: 204 };
    },
  },
  {
    method: 'POST',
    pattern: /^\/auth\/logout$/,
    handler: () => {
      writeSession(null);
      return { status: 204 };
    },
  },

  // ---- registry (public) --------------------------------------------------
  { method: 'GET', pattern: /^\/batches\/stats$/, handler: () => ({ body: REGISTRY_STATS }) },
  {
    method: 'GET',
    pattern: /^\/batches\/recent$/,
    handler: ({ query }) => ({
      body: RECENT_ALERTS.slice(0, Number(query.get('limit') ?? 5)),
    }),
  },
  { method: 'GET', pattern: /^\/registry\/coverage$/, handler: () => ({ body: COVERAGE }) },
  {
    method: 'GET',
    pattern: /^\/batches\/search$/,
    handler: ({ query }) => {
      const q = (query.get('q') ?? '').trim().toLowerCase();
      const manufacturer = (query.get('manufacturer') ?? '').trim().toLowerCase();
      const reason = (query.get('reason') ?? '').trim().toLowerCase();

      const lab = (query.get('lab') ?? '').trim().toLowerCase();
      const from = query.get('from') ?? '';
      const to = query.get('to') ?? '';

      let rows = ALL_RECORDS.filter((row) => {
        const haystack =
          `${row.drugName} ${row.batchNumber} ${row.manufacturer} ${row.nsqReason}`.toLowerCase();
        if (q && !haystack.includes(q)) return false;
        if (manufacturer && !row.manufacturer.toLowerCase().includes(manufacturer)) return false;
        if (reason && !row.nsqReason.toLowerCase().includes(reason)) return false;
        if (lab && !(row.testingLab ?? '').toLowerCase().includes(lab)) return false;
        if (from && row.alertPublishedAt < from) return false;
        if (to && row.alertPublishedAt > `${to}T23:59:59Z`) return false;
        return true;
      });

      // The real endpoint allowlists the sort column — it is never interpolated
      // into SQL (CLAUDE.md §3.3).
      const ascending = query.get('sort') === 'published_asc';
      rows = [...rows].sort((a, b) =>
        ascending
          ? a.alertPublishedAt.localeCompare(b.alertPublishedAt)
          : b.alertPublishedAt.localeCompare(a.alertPublishedAt),
      );

      const page = Math.max(1, Number(query.get('page') ?? 1));
      const limit = Math.min(100, Math.max(1, Number(query.get('limit') ?? 20)));
      const start = (page - 1) * limit;

      return {
        body: { results: rows.slice(start, start + limit), total: rows.length, page, limit },
      };
    },
  },
  {
    method: 'GET',
    pattern: /^\/batches\/facets$/,
    // Changes only on ingest, so the real one is cached alongside the
    // aggregation endpoints.
    handler: () => ({ body: FACETS }),
  },
  {
    method: 'GET',
    pattern: /^\/batches\/([^/]+)$/,
    handler: ({ params }) => {
      const record = ALL_RECORDS.find((item) => item.id === params[0]);
      return record ? { body: record } : { status: 404, body: { detail: 'Not found' } };
    },
  },

  // ---- scan --------------------------------------------------------------
  {
    method: 'GET',
    pattern: /^\/scan\/summary$/,
    handler: () => (readSessionRole() ? { body: SCAN_SUMMARY } : unauthenticated),
  },
  {
    method: 'GET',
    pattern: /^\/scan\/history$/,
    handler: ({ query }) => {
      if (!readSessionRole()) return unauthenticated;

      const q = (query.get('q') ?? '').trim().toLowerCase();
      const verdict = query.get('verdict') ?? '';
      const from = query.get('from') ?? '';
      const to = query.get('to') ?? '';

      const rows = SCAN_HISTORY.filter((row) => {
        if (deleted.has(row.id)) return false;
        if (q && !`${row.batchNumber} ${row.drugName ?? ''}`.toLowerCase().includes(q))
          return false;
        if (verdict && row.verdict !== verdict) return false;
        if (from && row.verifiedAt < from) return false;
        // `to` is a date; compare against end of that day.
        if (to && row.verifiedAt > `${to}T23:59:59Z`) return false;
        return true;
      });

      const page = Math.max(1, Number(query.get('page') ?? 1));
      const limit = Math.min(100, Math.max(1, Number(query.get('limit') ?? 20)));
      const start = (page - 1) * limit;
      return {
        body: { results: rows.slice(start, start + limit), total: rows.length, page, limit },
      };
    },
  },
  {
    method: 'DELETE',
    pattern: /^\/scan\/([^/]+)$/,
    handler: ({ params }) => {
      if (!readSessionRole()) return unauthenticated;
      deleted.add(params[0] ?? '');
      return { status: 204 };
    },
  },
  {
    method: 'POST',
    pattern: /^\/scan\/(?:verify|manual)$/,
    handler: ({ body }) => ({
      body: resultForBatch(typeof body.batchNumber === 'string' ? body.batchNumber : ''),
    }),
  },
  {
    method: 'POST',
    pattern: /^\/scan\/image$/,
    // Returns extracted fields for confirmation — it does NOT verify (I4).
    // Confidences are deliberately mixed so P6 can mark the weak ones.
    handler: () => ({
      body: {
        scanId: 'scan-pending',
        batchNumber: 'BTX1234',
        drugName: 'Paracetamol 500mg IP',
        manufacturer: 'Sun Pharmaceutical Industries Ltd',
        mfgDate: '2025-02-01',
        expDate: '2027-01-31',
        confidence: {
          batchNumber: 0.72,
          drugName: 0.96,
          manufacturer: 0.88,
          mfgDate: 0.94,
          expDate: 0.61,
        },
        // Normalised 0–1. Rough bands down a strip, enough to exercise the
        // tap-a-field-highlight-the-region interaction.
        regions: {
          drugName: { x: 0.08, y: 0.12, width: 0.62, height: 0.13 },
          manufacturer: { x: 0.08, y: 0.29, width: 0.55, height: 0.1 },
          batchNumber: { x: 0.08, y: 0.52, width: 0.4, height: 0.11 },
          mfgDate: { x: 0.08, y: 0.66, width: 0.36, height: 0.1 },
          expDate: { x: 0.52, y: 0.66, width: 0.36, height: 0.1 },
        },
        imageUrl: null,
      },
    }),
  },
  {
    method: 'POST',
    pattern: /^\/scan\/([^/]+)\/monitor$/,
    handler: () => ({ body: { enrolled: true } }),
  },
  {
    method: 'GET',
    pattern: /^\/scan\/([^/]+)$/,
    handler: ({ params }) => {
      const scan = SCANS[params[0] ?? ''];
      return scan ? { body: scan } : { status: 404, body: { detail: 'Not found' } };
    },
  },

  // ---- pharmacist inventory (P12–P15) ------------------------------------
  {
    method: 'GET',
    pattern: /^\/pharmacy\/summary$/,
    handler: () => {
      const role = readSessionRole();
      // Role is enforced server-side; the route guard is only a UX affordance.
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      return { body: PHARMACY_SUMMARY };
    },
  },
  {
    method: 'GET',
    pattern: /^\/pharmacy\/relevant-alerts$/,
    handler: ({ query }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      return { body: RELEVANT_ALERTS.slice(0, Number(query.get('limit') ?? 5)) };
    },
  },
  {
    method: 'GET',
    pattern: /^\/inventory$/,
    handler: ({ query }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;

      const status = query.get('status') ?? '';
      const q = (query.get('q') ?? '').trim().toLowerCase();
      const rows = INVENTORY.filter((item) => {
        if (status && item.status !== status) return false;
        if (
          q &&
          !`${item.drugName} ${item.batchNumber} ${item.manufacturer}`.toLowerCase().includes(q)
        )
          return false;
        return true;
      });

      const page = Math.max(1, Number(query.get('page') ?? 1));
      const limit = Math.min(100, Math.max(1, Number(query.get('limit') ?? 20)));
      const start = (page - 1) * limit;
      return {
        body: { results: rows.slice(start, start + limit), total: rows.length, page, limit },
      };
    },
  },
  {
    method: 'POST',
    pattern: /^\/inventory\/check$/,
    handler: ({ body }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const ids = Array.isArray(body.ids) ? (body.ids as string[]) : [];
      const updated = INVENTORY.filter((item) => ids.includes(item.id));
      for (const item of updated) {
        // A check either matches a published alert or it does not. It never
        // produces a "safe" state (Invariant I2).
        const match = ALL_RECORDS.find((row) => row.batchNumber === item.batchNumber);
        item.status = match ? 'flagged' : 'no_alert_on_record';
        item.batchId = match?.id ?? null;
        item.nsqReason = match?.nsqReason ?? null;
        item.lastCheckedAt = new Date().toISOString();
      }
      return { body: updated };
    },
  },
  {
    method: 'POST',
    pattern: /^\/inventory\/bulk-check$/,
    handler: ({ body }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const rows = Array.isArray(body.rows) ? (body.rows as Record<string, unknown>[]) : [];
      return {
        body: rows.map((row) => {
          const batchNumber = String(row.batchNumber ?? '')
            .trim()
            .toUpperCase();
          const match = ALL_RECORDS.find((record) => record.batchNumber === batchNumber);
          return {
            rowNumber: row.rowNumber,
            batchNumber,
            drugName: row.drugName ?? match?.drugName ?? null,
            manufacturer: row.manufacturer ?? match?.manufacturer ?? null,
            quantity: row.quantity ?? null,
            verdict: match
              ? 'recalled'
              : /^[A-Z0-9-]{4,}$/.test(batchNumber)
                ? 'no_alert_on_record'
                : 'not_in_registry',
            batchId: match?.id ?? null,
            nsqReason: match?.nsqReason ?? null,
          };
        }),
      };
    },
  },
  {
    method: 'POST',
    pattern: /^\/inventory\/bulk$/,
    handler: ({ body }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const rows = Array.isArray(body.rows) ? (body.rows as Record<string, unknown>[]) : [];
      let imported = 0;
      for (const row of rows) {
        const batchNumber = String(row.batchNumber ?? '');
        if (INVENTORY.some((item) => item.batchNumber === batchNumber)) continue;
        INVENTORY.push({
          id: `inv-${String(INVENTORY.length + 1)}`,
          drugName: String(row.drugName ?? batchNumber),
          batchNumber,
          manufacturer: String(row.manufacturer ?? '—'),
          quantity: Number(row.quantity ?? 0),
          expiryDate: null,
          status: row.verdict === 'recalled' ? 'flagged' : 'no_alert_on_record',
          lastCheckedAt: new Date().toISOString(),
          batchId: (row.batchId as string | null) ?? null,
          nsqReason: (row.nsqReason as string | null) ?? null,
          action: 'none',
        });
        imported += 1;
      }
      return { status: 201, body: { imported } };
    },
  },
  {
    method: 'POST',
    pattern: /^\/inventory$/,
    handler: ({ body }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const item = {
        id: `inv-${String(INVENTORY.length + 1)}`,
        drugName: String(body.drugName ?? ''),
        batchNumber: String(body.batchNumber ?? ''),
        manufacturer: String(body.manufacturer ?? ''),
        quantity: Number(body.quantity ?? 0),
        expiryDate: (body.expiryDate as string | null) ?? null,
        status: 'unverified' as const,
        lastCheckedAt: null,
        batchId: null,
        nsqReason: null,
        action: 'none' as const,
      };
      INVENTORY.push(item);
      return { status: 201, body: item };
    },
  },
  {
    method: 'DELETE',
    pattern: /^\/inventory\/([^/]+)$/,
    handler: ({ params }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const index = INVENTORY.findIndex((item) => item.id === params[0]);
      if (index >= 0) INVENTORY.splice(index, 1);
      return { status: 204 };
    },
  },
  {
    method: 'PATCH',
    pattern: /^\/inventory\/([^/]+)$/,
    handler: ({ params, body }) => {
      const role = readSessionRole();
      if (role !== 'pharmacist' && role !== 'admin') return forbidden;
      const item = INVENTORY.find((row) => row.id === params[0]);
      if (!item) return { status: 404, body: { detail: 'Not found' } };
      if (typeof body.action === 'string') item.action = body.action as typeof item.action;
      if (typeof body.quantity === 'number') item.quantity = body.quantity;
      if (typeof body.drugName === 'string') item.drugName = body.drugName;
      if (typeof body.manufacturer === 'string') item.manufacturer = body.manufacturer;
      return { body: item };
    },
  },

  // ---- problem reports ----------------------------------------------------
  {
    method: 'POST',
    pattern: /^\/reports$/,
    handler: ({ body }) => {
      const description = typeof body.description === 'string' ? body.description.trim() : '';
      if (description.length < 10) {
        return { status: 422, body: { detail: 'Please describe the problem.' } };
      }
      return { status: 201, body: { id: 'rep-1', reference: 'AC-2608-4417' } };
    },
  },

  // ---- admin review queue (Invariant I3) ---------------------------------
  {
    method: 'GET',
    pattern: /^\/admin\/review$/,
    handler: () => (readSessionRole() === 'admin' ? { body: reviewQueuePage() } : forbidden),
  },
  {
    method: 'POST',
    pattern: /^\/admin\/review\/([^/]+)\/approve$/,
    handler: ({ params }) =>
      readSessionRole() === 'admin'
        ? { body: decideReviewItem(params[0]!, 'approved') }
        : forbidden,
  },
  {
    method: 'POST',
    pattern: /^\/admin\/review\/([^/]+)\/reject$/,
    handler: ({ params, body }) =>
      readSessionRole() === 'admin'
        ? { body: decideReviewItem(params[0]!, 'rejected', body.reason as string | undefined) }
        : forbidden,
  },
  {
    method: 'GET',
    pattern: /^\/admin\/audit$/,
    handler: () =>
      readSessionRole() === 'admin'
        ? { body: { results: AUDIT_TRAIL, total: AUDIT_TRAIL.length, page: 1, limit: 50 } }
        : forbidden,
  },

  // ---- alerts (backward channel) -----------------------------------------
  {
    method: 'GET',
    pattern: /^\/alerts\/unread-count$/,
    handler: () =>
      readSessionRole()
        ? { body: { count: USER_ALERTS.filter((alert) => !alert.read).length } }
        : { body: { count: 0 } },
  },
  {
    method: 'GET',
    pattern: /^\/alerts$/,
    handler: () =>
      readSessionRole()
        ? { body: [...USER_ALERTS].sort((a, b) => Number(a.read) - Number(b.read)) }
        : unauthenticated,
  },
  {
    method: 'PATCH',
    pattern: /^\/alerts\/([^/]+)\/read$/,
    handler: ({ params }) => {
      if (!readSessionRole()) return unauthenticated;
      const alert = USER_ALERTS.find((item) => item.id === params[0]);
      // Owner-filtered server-side; an alert belonging to someone else is a 404,
      // not a 403 — a 403 would confirm it exists (CLAUDE.md §3.2).
      if (!alert) return { status: 404, body: { detail: 'Not found' } };
      alert.read = true;
      return { status: 204 };
    },
  },
  {
    method: 'PATCH',
    pattern: /^\/alerts\/([^/]+)\/dismiss$/,
    handler: ({ params }) => {
      if (!readSessionRole()) return unauthenticated;
      const index = USER_ALERTS.findIndex((item) => item.id === params[0]);
      if (index < 0) return { status: 404, body: { detail: 'Not found' } };
      USER_ALERTS.splice(index, 1);
      return { status: 204 };
    },
  },
];

function jsonResponse(status: number, body: unknown): Response {
  if (status === 204 || body === undefined) {
    return new Response(null, { status });
  }
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/** Replace global fetch with the mock router. Idempotent. */
export function installMockApi(): void {
  const originalFetch = window.fetch.bind(window);

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const rawUrl =
      typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;

    // Anything not aimed at our API goes straight through — Vite HMR, assets,
    // fonts, everything.
    if (!rawUrl.startsWith(BASE)) return originalFetch(input, init);

    const parsed = new URL(rawUrl);
    const path = parsed.pathname.replace(/\/$/, '') || '/';
    const method = (
      init?.method ?? (typeof input === 'object' && 'method' in input ? input.method : 'GET')
    ).toUpperCase();

    const route = routes.find((candidate) => {
      return candidate.method === method && candidate.pattern.test(path);
    });

    if (!route) {
      return jsonResponse(404, { detail: `No mock handler for ${method} ${path}` });
    }

    let body: Record<string, unknown> = {};
    const rawBody = init?.body;
    if (typeof rawBody === 'string') {
      try {
        body = JSON.parse(rawBody) as Record<string, unknown>;
      } catch {
        body = {};
      }
    }

    const match = route.pattern.exec(path);
    const params = match ? match.slice(1) : [];

    // Verification is the slow path in reality; give it a longer delay so the
    // P5 progress states are worth looking at.
    const isVerify = /^\/scan\/(verify|manual)$/.test(path);
    await new Promise((resolve) => setTimeout(resolve, isVerify ? 900 : NETWORK_MS));

    const result = route.handler({ params, query: parsed.searchParams, body });
    return jsonResponse(result.status ?? 200, result.body);
  };
}
