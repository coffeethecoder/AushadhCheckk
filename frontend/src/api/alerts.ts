/** Backward-channel alerts — the user's own flagged batches (P9). */
import { request } from './client';
import type { Verdict } from './types';

export interface UserAlert {
  id: string;
  scanId: string;
  batchId: string;
  drugName: string;
  batchNumber: string;
  manufacturer: string;
  nsqReason: string;
  alertPublishedAt: string;
  notifiedAt: string;
  read: boolean;
}

/** Server filters by owner in the same query (CLAUDE.md §3.2). */
export function list(): Promise<UserAlert[]> {
  return request<UserAlert[]>('/alerts');
}

export function unreadCount(): Promise<{ count: number }> {
  return request<{ count: number }>('/alerts/unread-count');
}

export function markRead(id: string): Promise<void> {
  return request<void>(`/alerts/${encodeURIComponent(id)}/read`, { method: 'PATCH' });
}

export function dismiss(id: string): Promise<void> {
  return request<void>(`/alerts/${encodeURIComponent(id)}/dismiss`, { method: 'PATCH' });
}

/** One row in the user's scan history (P8). */
export interface ScanHistoryItem {
  id: string;
  verdict: Verdict;
  batchNumber: string;
  drugName: string | null;
  manufacturer: string | null;
  verifiedAt: string;
}
