/** Registry lookups. Public — no auth required (P11). */
import { request } from './client';
import type { BatchRecord, RegistryFacets, RegistryStats, SearchResults } from './types';

/** Live counters for the landing page (P1). */
export function stats(): Promise<RegistryStats> {
  return request<RegistryStats>('/batches/stats');
}

/** One registry record, with full provenance (P10). Public and shareable. */
export function get(id: string): Promise<BatchRecord> {
  return request<BatchRecord>(`/batches/${encodeURIComponent(id)}`);
}

/** Most recently published CDSCO alerts, newest first. */
export function recentAlerts(limit = 5): Promise<BatchRecord[]> {
  return request<BatchRecord[]>('/batches/recent', { query: { limit } });
}

export interface SearchParams {
  q?: string;
  manufacturer?: string;
  reason?: string;
  lab?: string;
  from?: string;
  to?: string;
  /** Server allowlists this; it is never interpolated into SQL (CLAUDE.md §3.3). */
  sort?: 'published_desc' | 'published_asc';
  page?: number;
  limit?: number;
}

/**
 * Full-text search over published alerts. Public — no auth.
 *
 * This is the queryable interface CDSCO does not provide, which is a large part
 * of the "publication is not delivery" argument (P11).
 */
export function search(params: SearchParams): Promise<SearchResults> {
  return request<SearchResults>('/batches/search', {
    query: {
      ...(params.q ? { q: params.q } : {}),
      ...(params.manufacturer ? { manufacturer: params.manufacturer } : {}),
      ...(params.reason ? { reason: params.reason } : {}),
      ...(params.lab ? { lab: params.lab } : {}),
      ...(params.from ? { from: params.from } : {}),
      ...(params.to ? { to: params.to } : {}),
      sort: params.sort ?? 'published_desc',
      page: params.page ?? 1,
      limit: params.limit ?? 20,
    },
  });
}

/**
 * Distinct values for the P11 filter dropdowns. Derived from the registry, so
 * the filters can never offer a value that matches nothing.
 *
 * NEW ENDPOINT — not in the §5 list. Cacheable: it changes only on ingest.
 */
export function facets(): Promise<RegistryFacets> {
  return request<RegistryFacets>('/batches/facets');
}



export interface RecallStats {
  monthly: Array<{
    month: string;
    count: number;
  }>;

  byState: Array<{
    state: string;
    zone?: string;
    count: number;
  }>;

  byZone: Array<{
    zone: string;
    count: number;
  }>;

  totalAlerts: number;

  dateRange?: {
    from: string;
    to: string;
  };
}

export async function recallStats(params?: {
  from?: string;
  to?: string;
  state?: string;
  zone?: string;
}): Promise<RecallStats> {
  return request<RecallStats>('/batches/stats/recalls', {
    query: {
      ...(params?.from ? { from: params.from } : {}),
      ...(params?.to ? { to: params.to } : {}),
      ...(params?.state ? { state: params.state } : {}),
      ...(params?.zone ? { zone: params.zone } : {}),
    },
  });
}