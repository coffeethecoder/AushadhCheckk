/** Scan and verification endpoints. */
import { request, upload } from './client';
import type { ScanHistoryItem, Verdict, VerificationResult } from './types';

/**
 * Where a field was found on the image, normalised 0–1 relative to the image's
 * own width and height so it survives any display scaling.
 */
export interface TextRegion {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Fields the ML pipeline read, for the user to confirm (P6). */
export interface ExtractedFields {
  scanId: string;
  batchNumber: string | null;
  drugName: string | null;
  manufacturer: string | null;
  mfgDate: string | null;
  expDate: string | null;
  /** Per-field confidence, 0–1. Low-confidence fields are marked in the UI. */
  confidence: Record<string, number>;
  /** Optional. Absent when the pipeline cannot localise a field. */
  regions?: Record<string, TextRegion>;
  imageUrl: string | null;
  /** Verbatim lines OCR read from the strip. Fed back to /scan/verify so the
   *  packaging checks can compare what was printed against what was confirmed. */
  rawText?: string[];
  /** Packaging MEASUREMENTS from the photo. Deliberately opaque: the server
   *  applies the thresholds and writes the wording, so there is nothing here
   *  worth reading or editing on the client. Pass it through untouched. */
  packagingEvidence?: unknown;
}

export interface ConfirmedFields {
  scanId?: string;
  batchNumber: string;
  drugName?: string;
  manufacturer?: string;
  mfgDate?: string;
  expDate?: string;
  /** Passed through from the photo step. Its ABSENCE is what makes `packaging`
   *  null for a manual entry — there is no packaging to examine. */
  rawText?: string[];
  /** Opaque measurements from the photo step. See ExtractedFields. */
  packagingEvidence?: unknown;
}

/**
 * Upload a strip photo. Returns extracted fields for confirmation — it does NOT
 * verify. Invariant I4: we never verify against unconfirmed machine-read text.
 */
export function uploadImage(formData: FormData, signal?: AbortSignal): Promise<ExtractedFields> {
  return upload<ExtractedFields>('/scan/image', formData, signal);
}

/** Deterministic registry lookup on user-confirmed fields (Invariant I1). */
export function verify(fields: ConfirmedFields): Promise<VerificationResult> {
  return request<VerificationResult>('/scan/verify', { method: 'POST', body: fields });
}

/** Batch number only — skips the ML pipeline entirely. Works offline (P5). */
export function manual(batchNumber: string): Promise<VerificationResult> {
  return request<VerificationResult>('/scan/manual', {
    method: 'POST',
    body: { batchNumber },
  });
}

/** Full detail for a past scan. The server filters by owner (CLAUDE.md §3.2). */
export function getScan(id: string): Promise<VerificationResult> {
  return request<VerificationResult>(`/scan/${encodeURIComponent(id)}`);
}

/** Zone 5 — enroll this batch in the backward channel. */
export function enrollMonitoring(scanId: string): Promise<{ enrolled: boolean }> {
  return request<{ enrolled: boolean }>(`/scan/${encodeURIComponent(scanId)}/monitor`, {
    method: 'POST',
  });
}

/**
 * Per-user counts for the patient dashboard.
 *
 * NEW ENDPOINT — not in the §5 list. The dashboard needs owner-scoped totals and
 * deriving them client-side from paginated history is wrong. Flag to whoever
 * builds L4.
 *
 * Deliberately no "safe" count: `no_alert_on_record` totals must never be
 * presented as a clean bill of health (Invariant I2).
 */
export interface ScanSummary {
  totalScans: number;
  withPublishedAlert: number;
  noAlertOnRecord: number;
  notMatched: number;
  monitoredBatches: number;
}

export function summary(): Promise<ScanSummary> {
  return request<ScanSummary>('/scan/summary');
}

export interface HistoryParams {
  /** Batch-number search. */
  q?: string;
  verdict?: Verdict;
  from?: string;
  to?: string;
  page?: number;
  limit?: number;
}

export interface HistoryResults {
  results: ScanHistoryItem[];
  total: number;
  page: number;
  limit: number;
}

/** Paginated scan history, newest first. Owner-filtered server-side (P8). */
export function history(params: HistoryParams = {}): Promise<HistoryResults> {
  return request<HistoryResults>('/scan/history', {
    query: {
      ...(params.q ? { q: params.q } : {}),
      ...(params.verdict ? { verdict: params.verdict } : {}),
      ...(params.from ? { from: params.from } : {}),
      ...(params.to ? { to: params.to } : {}),
      page: params.page ?? 1,
      limit: params.limit ?? 20,
    },
  });
}

/**
 * Delete one scan. The server filters by owner in the same query — a scan
 * belonging to someone else is a 404, not a 403 (CLAUDE.md §3.2).
 */
export function remove(id: string): Promise<void> {
  return request<void>(`/scan/${encodeURIComponent(id)}`, { method: 'DELETE' });
}
