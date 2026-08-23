/**
 * Admin endpoints (P16). Every one is admin-guarded server-side (CLAUDE.md
 * §3.2) — the /admin route guard in React is a UX affordance, not the control.
 */
import { request } from './client';

/** Scan volume by verdict. Three states, no "safe" bucket (Invariant I2). */
export interface VerdictSplit {
  recalled: number;
  noAlertOnRecord: number;
  notInRegistry: number;
}

export interface AdminStats {
  registrySize: number;
  alertsPublished: number;
  registryUpdatedAt: string | null;

  totalScans: number;
  scansByVerdict: VerdictSplit;

  accounts: number;

  /**
   * Null until it is actually measured — never a stand-in figure.
   *
   * `parseAccuracy` needs the ML pipeline and a labelled held-out set;
   * `alertsDelivered` and `reviewQueueDepth` need the backward channel and the
   * ingestion review queue. The UI must render "not measured" for null rather
   * than substituting a plausible number, because this is the page whose
   * figures get screenshotted and quoted.
   */
  parseAccuracy: number | null;
  alertsDelivered: number | null;
  reviewQueueDepth: number | null;
}

export function stats(): Promise<AdminStats> {
  return request<AdminStats>('/admin/stats');
}
