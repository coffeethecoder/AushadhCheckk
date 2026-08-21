/** Registry lookups. Public — no auth required (P11). */
import { request } from './client';
import type { BatchRecord, RegistryStats } from './types';

/** Live counters for the landing page (P1). */
export function stats(): Promise<RegistryStats> {
  return request<RegistryStats>('/batches/stats');
}

/** Most recently published CDSCO alerts, newest first. */
export function recentAlerts(limit = 5): Promise<BatchRecord[]> {
  return request<BatchRecord[]>('/batches/recent', { query: { limit } });
}
