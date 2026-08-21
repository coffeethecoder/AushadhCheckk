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

/** Perform a JSON request. Throws {@link ApiError} on any non-2xx response. */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, query } = options;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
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
  let response: Response;
  try {
    response = await fetch(buildUrl(path), {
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

  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as T;
}
