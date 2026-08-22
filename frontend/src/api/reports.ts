/**
 * Problem reports (P14).
 *
 * NOT in the §1 tree or the §5 endpoint list — added because P7 State A offers a
 * report action and the mockup has a report form, but no endpoint existed.
 *
 * IMPORTANT NAMING: this is not the "backward channel". That name means the
 * re-check-and-notify system in L5, and reusing it here muddles the
 * differentiator.
 *
 * It also does NOT file anything with a regulator. Claiming to have reported a
 * medicine to CDSCO when we have not would be indefensible; the page links out
 * to the official PvPI route for that instead.
 */
import { request } from './client';

export type ReportKind =
  /** "This medicine looks wrong" — sent to us, not to a regulator. */
  | 'suspected_quality_issue'
  /** "Your registry record is wrong" — the highest-value kind for data quality. */
  | 'registry_data_error'
  /** "The app is broken." */
  | 'app_problem';

export interface ReportPayload {
  kind: ReportKind;
  /** Free text. Server caps the length and treats it as data (CLAUDE.md §3.3). */
  description: string;
  /** Whichever context the user came from. All optional. */
  batchNumber?: string;
  scanId?: string;
  batchId?: string;
  /** Optional, for follow-up. Never required — a guest can report. */
  contactEmail?: string;
}

export interface ReportReceipt {
  id: string;
  /** Short human-quotable reference, shown on the confirmation screen. */
  reference: string;
}

export function submit(payload: ReportPayload): Promise<ReportReceipt> {
  return request<ReportReceipt>('/reports', { method: 'POST', body: payload });
}
