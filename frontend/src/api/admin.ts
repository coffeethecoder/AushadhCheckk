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

/* -------------------------------- activity -------------------------------- */

/** Alerts published in one calendar month, with the running registry total. */
export interface MonthlyAlerts {
  month: string;
  alerts: number;
  cumulative: number;
}

/** One real ingest of a source document. */
export interface IngestSource {
  documentName: string;
  ingestedAt: string;
  status: string;
  alerts: number;
  monthYear: string | null;
}

/**
 * Publication history and real ingest records.
 *
 * These panels used to be drawn from hardcoded sample arrays — a monthly ingest
 * cadence that never happened, and a review-queue depth that contradicted the
 * queue page one click away. Both now come from the database.
 */
export interface AdminActivity {
  alertsByMonth: MonthlyAlerts[];
  recentIngests: IngestSource[];
}

export function activity(months = 6, ingests = 5): Promise<AdminActivity> {
  return request<AdminActivity>(
    `/admin/activity?months=${String(months)}&ingests=${String(ingests)}`,
  );
}

/* ------------------------------ review queue ------------------------------ */

/** Why a parsed row landed in the queue rather than the registry (I3). */
export type FailureReason =
  | 'low_confidence'
  | 'ambiguous_batch'
  | 'split_row'
  | 'missing_field'
  | 'duplicate_candidate'
  | 'llm_extracted';

/** How the row was extracted. `llm_fallback` never auto-commits (Invariant I3). */
export type ExtractionMethod = 'deterministic' | 'llm_fallback';

export type ReviewStatus = 'pending' | 'approved' | 'rejected';

/** The editable structured row an admin approves or rejects. */
export interface ReviewDraft {
  drugName: string | null;
  batchNo: string | null;
  manufacturer: string | null;
  alertType: string | null;
  authority: string | null;
  month: string | null;
}

export interface ReviewItem {
  id: string;
  ingestRun: string;
  sourcePdf: string;
  page: number | null;
  failureReason: FailureReason;
  extraction: ExtractionMethod;
  confidence: number | null;
  status: ReviewStatus;
  rejectReason: string | null;
  resolvedVia: string | null;
  resolvedAt: string | null;
  /** The registry record an approval produced. Null until approved. */
  committedAlertId: string | null;
  draft: ReviewDraft;
  /** Verbatim source lines. Shown as data — never interpreted (§3.6). */
  raw: string[];
  createdAt: string;
}

export interface ReviewResults {
  results: ReviewItem[];
  total: number;
  page: number;
  limit: number;
  pendingTotal: number;
}

export interface ReviewParams {
  status?: ReviewStatus | 'all';
  q?: string;
  page?: number;
  limit?: number;
}

export function reviewQueue(params: ReviewParams = {}): Promise<ReviewResults> {
  return request<ReviewResults>('/admin/review', {
    query: {
      status: params.status ?? 'pending',
      ...(params.q ? { q: params.q } : {}),
      page: params.page ?? 1,
      limit: params.limit ?? 50,
    },
  });
}

/**
 * Commit a queued row to the registry, optionally with reviewer corrections.
 *
 * A row already decided returns 409 — two admins working the queue must not
 * overwrite each other.
 */
export function approveReviewItem(id: string, draft?: Partial<ReviewDraft>): Promise<ReviewItem> {
  return request<ReviewItem>(`/admin/review/${encodeURIComponent(id)}/approve`, {
    method: 'POST',
    body: draft ? { draft } : {},
  });
}

/** Reject a queued row. A reason is required and is recorded in the audit trail. */
export function rejectReviewItem(id: string, reason: string): Promise<ReviewItem> {
  return request<ReviewItem>(`/admin/review/${encodeURIComponent(id)}/reject`, {
    method: 'POST',
    body: { reason },
  });
}

/** One immutable record of a privileged action (§3.11). */
export interface AuditEntry {
  id: string;
  actorId: string | null;
  actorRole: string | null;
  action: string;
  entityType: string;
  entityId: string | null;
  note: string | null;
  createdAt: string;
}

export interface AuditResults {
  results: AuditEntry[];
  total: number;
  page: number;
  limit: number;
}

export function auditTrail(page = 1, limit = 50): Promise<AuditResults> {
  return request<AuditResults>('/admin/audit', { query: { page, limit } });
}
