/**
 * Session-renewal behaviour of the API client.
 *
 * The access token lives 15 minutes and the refresh token 30 days. Before this
 * was wired, nothing ever called /auth/refresh, so every session ended after 15
 * minutes despite the server being willing to renew it.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { request } from './client';
import { ApiError } from './types';

const BASE = 'http://localhost:8000';

/** Build a fetch stub driven by a queue of per-URL responses. */
function stubFetch(handler: (url: string, init?: RequestInit) => Response) {
  const calls: string[] = [];
  const spy = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    calls.push(`${init?.method ?? 'GET'} ${url.replace(BASE, '')}`);
    return Promise.resolve(handler(url, init));
  });
  vi.stubGlobal('fetch', spy);
  return calls;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('session renewal', () => {
  it('refreshes once on 401 and replays the original request', async () => {
    let meCalls = 0;
    const calls = stubFetch((url) => {
      if (url.includes('/auth/refresh')) return new Response(null, { status: 200 });
      meCalls += 1;
      // First attempt: token expired. After the refresh, it works.
      return meCalls === 1 ? json({ detail: 'Not authenticated' }, 401) : json({ name: 'Rohan' });
    });

    await expect(request<{ name: string }>('/auth/me')).resolves.toEqual({ name: 'Rohan' });
    expect(calls).toEqual(['GET /auth/me', 'POST /auth/refresh', 'GET /auth/me']);
  });

  it('gives up after one refresh — never loops', async () => {
    const calls = stubFetch((url) =>
      url.includes('/auth/refresh')
        ? new Response(null, { status: 200 })
        : json({ detail: 'Not authenticated' }, 401),
    );

    await expect(request('/scan/summary')).rejects.toBeInstanceOf(ApiError);
    // Exactly one refresh, and the request is attempted twice — not endlessly.
    expect(calls.filter((c) => c.includes('/auth/refresh'))).toHaveLength(1);
    expect(calls.filter((c) => c.includes('/scan/summary'))).toHaveLength(2);
  });

  it('does not attempt a refresh when the refresh itself fails', async () => {
    const calls = stubFetch((url) =>
      url.includes('/auth/refresh')
        ? new Response(null, { status: 401 })
        : json({ detail: 'Not authenticated' }, 401),
    );

    await expect(request('/auth/me')).rejects.toMatchObject({ status: 401 });
    // One refresh attempt, no replay, because renewal was refused.
    expect(calls).toEqual(['GET /auth/me', 'POST /auth/refresh']);
  });

  it('never refreshes on a failed login', async () => {
    // A 401 from /auth/login means the password was wrong. Rotating the session
    // behind that would turn a failed sign-in into a confusing success.
    const calls = stubFetch(() => json({ detail: 'Invalid email or password' }, 401));

    await expect(
      request('/auth/login', { method: 'POST', body: { email: 'a@b.c', password: 'x' } }),
    ).rejects.toMatchObject({ status: 401 });
    expect(calls).toEqual(['POST /auth/login']);
  });

  it('shares one refresh across concurrent 401s', async () => {
    // Refresh ROTATES the token, and replaying a spent one revokes the whole
    // family (CLAUDE.md §3.1). Five parallel refreshes would therefore log the
    // user out — the stampede looks identical to token theft.
    let refreshes = 0;
    let expired = true;
    stubFetch((url) => {
      if (url.includes('/auth/refresh')) {
        refreshes += 1;
        expired = false;
        return new Response(null, { status: 200 });
      }
      return expired ? json({ detail: 'Not authenticated' }, 401) : json({ ok: true });
    });

    const results = await Promise.all([
      request('/scan/summary'),
      request('/scan/history'),
      request('/alerts/unread-count'),
      request('/batches/stats'),
      request('/auth/me'),
    ]);

    expect(results).toHaveLength(5);
    expect(refreshes).toBe(1);
  });

  it('leaves non-401 failures alone', async () => {
    const calls = stubFetch(() => json({ detail: 'Not found' }, 404));

    await expect(request('/batches/nope')).rejects.toMatchObject({ status: 404 });
    expect(calls).toEqual(['GET /batches/nope']);
  });
});
