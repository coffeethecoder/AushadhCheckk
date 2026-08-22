/**
 * Pharmacist inventory (P12–P15).
 *
 * Every one of these is owner-scoped: a pharmacy sees only its own stock, and
 * the server filters by owner in the same query (CLAUDE.md §3.2). The role guard
 * on the route is a UX affordance, not the control.
 */
import { request } from './client';
import type {
  BatchRecord,
  BulkCheckResult,
  BulkRow,
  InventoryAction,
  InventoryItem,
  InventoryStatus,
  PharmacySummary,
} from './types';

/** NEW ENDPOINT — not in §5. Top-line counts for the dashboard. */
export function summary(): Promise<PharmacySummary> {
  return request<PharmacySummary>('/pharmacy/summary');
}

export interface InventoryParams {
  status?: InventoryStatus;
  q?: string;
  page?: number;
  limit?: number;
}

export interface InventoryResults {
  results: InventoryItem[];
  total: number;
  page: number;
  limit: number;
}

export function list(params: InventoryParams = {}): Promise<InventoryResults> {
  return request<InventoryResults>('/inventory', {
    query: {
      ...(params.status ? { status: params.status } : {}),
      ...(params.q ? { q: params.q } : {}),
      page: params.page ?? 1,
      limit: params.limit ?? 20,
    },
  });
}

/**
 * Published alerts affecting manufacturers this pharmacy actually stocks.
 *
 * NEW ENDPOINT — not in §5. Without the stock filter this is just the public
 * feed; with it, it is the reason a pharmacist opens the app.
 */
export function relevantAlerts(limit = 5): Promise<BatchRecord[]> {
  return request<BatchRecord[]>('/pharmacy/relevant-alerts', { query: { limit } });
}

export function updateAction(id: string, action: InventoryAction): Promise<InventoryItem> {
  return request<InventoryItem>(`/inventory/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: { action },
  });
}

export interface NewInventoryItem {
  drugName: string;
  batchNumber: string;
  manufacturer: string;
  quantity: number;
  expiryDate?: string;
}

/** Add a single item (P13 inline add row). */
export function create(item: NewInventoryItem): Promise<InventoryItem> {
  return request<InventoryItem>('/inventory', { method: 'POST', body: item });
}

export function update(
  id: string,
  patch: Partial<NewInventoryItem> & { action?: InventoryAction },
): Promise<InventoryItem> {
  return request<InventoryItem>(`/inventory/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: patch,
  });
}

/** Owner-filtered in the same query — someone else's item is a 404 (§3.2). */
export function remove(id: string): Promise<void> {
  return request<void>(`/inventory/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/**
 * Re-check selected items against the registry.
 *
 * NEW ENDPOINT — not in §5. Returns the updated items so the table can refresh
 * without a second round trip.
 */
export function check(ids: string[]): Promise<InventoryItem[]> {
  return request<InventoryItem[]>('/inventory/check', { method: 'POST', body: { ids } });
}

/**
 * Check a batch of parsed CSV rows (P14). Deliberately does NOT write to
 * inventory — the pharmacist reviews the results first, then imports.
 */
export function bulkCheck(rows: BulkRow[]): Promise<BulkCheckResult[]> {
  return request<BulkCheckResult[]>('/inventory/bulk-check', { method: 'POST', body: { rows } });
}

/** Import already-checked rows into inventory (P14, final step). */
export function importRows(rows: BulkCheckResult[]): Promise<{ imported: number }> {
  return request<{ imported: number }>('/inventory/bulk', { method: 'POST', body: { rows } });
}
