/** Backward-channel alerts — the user's own flagged batches (P9). */
import { request } from './client';

export interface UserAlert {
  id: string;
  /** Null when the originating scan has been deleted from history. */
  scanId: string | null;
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
