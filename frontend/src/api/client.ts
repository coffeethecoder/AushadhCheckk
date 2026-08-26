/**
 * Base API client. Every request goes through here — no bare `fetch` in
 * components (CLAUDE.md §4).
 *
 * Auth uses httpOnly cookies (CLAUDE.md §3.1), so there is no token to attach
 * and nothing to read from JavaScript. `credentials: 'include'` is what carries
 * the session; a 401 means "not signed in", not "token expired in memory".
 */
import { ApiError } from './types';

const BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';

interface RequestOptions {
  method?: Method;
  /** Parsed as JSON. Do not pass FormData here — use `upload` instead. */
  body?: unknown;
  signal?: AbortSignal;
  /** Query parameters. Undefined values are dropped. */
  query?: Record<string, string | number | boolean | undefined>;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(path.replace(/^\//, ''), `${BASE_URL.replace(/\/$/, '')}/`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      // Never put personal or sensitive data in a query string (CLAUDE.md §3.9).
      if (value !== undefined) url.searchParams.set(key, String(value));
    }
  }
  return url.toString();
}

async function toApiError(response: Response): Promise<ApiError> {
  let message = response.statusText || 'Request failed';
  let code: string | undefined;
  try {
    const data: unknown = await response.json();
    if (data && typeof data === 'object') {
      const record = data as Record<string, unknown>;
      if (typeof record.detail === 'string') message = record.detail;
      if (typeof record.code === 'string') code = record.code;
    }
  } catch {
    // Non-JSON error body. The status alone is enough.
  }
  return new ApiError(response.status, message, code);
}

/**
 * Endpoints that must never trigger a refresh attempt.
 *
 * `/auth/refresh` obviously — retrying it on its own 401 is an infinite loop.
 * The credential endpoints are excluded too: a 401 from `/auth/login` means the
 * password was wrong, and silently rotating the session behind that would turn
 * a failed sign-in into a confusing success.
 */
const NO_REFRESH = ['/auth/refresh', '/auth/login', '/auth/register', '/auth/logout'];

function isRefreshable(path: string): boolean {
  const clean = `/${path.replace(/^\//, '')}`;
  return !NO_REFRESH.some((p) => clean.startsWith(p));
}

/**
 * Public endpoints that do not require authentication.
 *
 * A 401 from these endpoints must not trigger /auth/refresh because
 * guests are explicitly allowed to access registry data.
 */
const PUBLIC_ENDPOINTS = [
  '/batches',
  '/batches/stats',
  '/batches/recent',
  '/batches/search',
  '/batches/facets',

  // Guest users are allowed to be unauthenticated.
  // /auth/me returns 401 when there is no active session,
  // which must NOT trigger a refresh attempt.
  '/auth/me',
];

/**
 * Returns true when the endpoint is part of the public registry API.
 */
function isPublicEndpoint(path: string): boolean {
  const clean = `/${path.replace(/^\//, '')}`;
  return PUBLIC_ENDPOINTS.some((endpoint) =>
    clean === endpoint || clean.startsWith(`${endpoint}/`)
  );
}

/**
 * A single in-flight refresh, shared by every caller.
 *
 * Without this, a page that fires five queries on mount would send five refresh
 * requests the moment the access token expires — and since refresh ROTATES the
 * token and reuse revokes the whole family (CLAUDE.md §3.1), four of them would
 * present an already-spent token and log the user out. The stampede would look
 * exactly like the token theft the rotation scheme is designed to punish.
 */
let refreshInFlight: Promise<boolean> | null = null;

function refreshSession(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const response = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        credentials: 'include',
      });
      return response.ok;
    } catch {
      return false;
    }
  })().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

/** Perform a JSON request. Throws {@link ApiError} on any non-2xx response. */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, query } = options;

  const send = async (): Promise<Response> => {
    try {
      return await fetch(buildUrl(path, query), {
        method,
        credentials: 'include',
        headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        ...(signal ? { signal } : {}),
      });
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') throw cause;
      // Network-level failure: offline, DNS, CORS preflight rejection.
      throw new ApiError(0, 'Could not reach the server', 'network_error');
    }
  };

  let response = await send();

  // The access token lives 15 minutes; the refresh token lives 30 days. Without
  // this, every session ended after 15 minutes even though the server was still
  // willing to renew it.
if (
  response.status === 401 &&
  isRefreshable(path) &&
  !isPublicEndpoint(path) &&
  (await refreshSession())
) {
  response = await send();
}

  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * Upload multipart form data (image scans).
 *
 * The server validates by magic bytes, re-encodes and strips EXIF regardless of
 * what we send (CLAUDE.md §3.4) — client-side checks here are UX only.
 */
export async function upload<T>(
  path: string,
  formData: FormData,
  signal?: AbortSignal,
): Promise<T> {
  const send = async (): Promise<Response> => {
    try {
      return await fetch(buildUrl(path), {
        method: 'POST',
        credentials: 'include',
        // Content-Type is set by the browser so the multipart boundary is correct.
        body: formData,
        ...(signal ? { signal } : {}),
      });
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') throw cause;
      throw new ApiError(0, 'Could not reach the server', 'network_error');
    }
  };

  let response = await send();

  // An upload is the longest thing a user does before submitting — the most
  // likely request to straddle the 15-minute expiry, and the most annoying to
  // lose, since the photo would have to be retaken.
  if (
  response.status === 401 &&
  isRefreshable(path) &&
  !isPublicEndpoint(path) &&
  (await refreshSession())
) {
  response = await send();
}

  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as T;
}
