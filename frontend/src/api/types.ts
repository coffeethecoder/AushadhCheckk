/**
 * Shared response types.
 *
 * These mirror the backend Pydantic response models. When the backend changes a
 * response shape, change it here in the same PR.
 */

/** Invariant I2: exactly three verdict states. There is no "safe" state. */
export type Verdict = 'recalled' | 'no_alert_on_record' | 'not_in_registry';

export type Role = 'patient' | 'pharmacist' | 'admin';

/** Delivery channels for backward-channel alerts (P20). */
export interface NotificationPreferences {
  email: boolean;
  sms: boolean;
}

/** Pharmacist-only. A business address — never a person's (CLAUDE.md §3.9). */
export interface PharmacyDetails {
  name: string;
  licenseNumber: string;
  address: string;
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  language: string;
  notifications: NotificationPreferences;
  /** Null for patients and admins. */
  pharmacy: PharmacyDetails | null;
}

/** A single CDSCO NSQ alert record. */
export interface BatchRecord {
  id: string;
  drugName: string;
  batchNumber: string;
  manufacturer: string;
  labelClaim: string | null;
  nsqReason: string;
  testingLab: string | null;
  alertPublishedAt: string;
  /**
   * Invariant I7: every record is traceable to its source document. P10 renders
   * all of this — it is what makes the page a citable artefact rather than an
   * assertion.
   */
  source: {
    /**
     * Null when the record came from the CDSCO portal's JSON feed, which
     * publishes no per-document URL or page. The backend returns null rather
     * than inventing a citation — a fabricated page number is worse than an
     * absent one — so every render site must guard these two.
     */
    pdfUrl: string | null;
    pageNumber: number | null;
    checksum: string | null;
    /** When our pipeline committed this row. */
    ingestedAt: string;
    /**
     * How the row was extracted. Invariant I3: `llm_fallback` rows never reach
     * the registry without passing the human review queue, so this pairs with
     * `adminVerified` below.
     */
    extractionMethod: 'deterministic' | 'llm_fallback';
  };
  /** True when a human approved this row in the review queue. */
  adminVerified: boolean;
}

export interface RegistryStats {
  batchRecords: number;
  alerts: number;
  scansPerformed: number;
  batchesMonitored: number;
  /** ISO date the registry was last updated from a CDSCO ingest. */
  registryUpdatedAt: string;
}

/**
 * Inventory status. Mirrors the verdict vocabulary deliberately — there is no
 * "safe" status here either (Invariant I2). `unverified` means we have not
 * checked this item yet, which is different from having found nothing.
 */
export type InventoryStatus = 'flagged' | 'no_alert_on_record' | 'unverified';

/** What a pharmacist has done about a flagged item (P15). */
export type InventoryAction = 'none' | 'quarantined' | 'returned' | 'disposed';

export interface InventoryItem {
  id: string;
  drugName: string;
  batchNumber: string;
  manufacturer: string;
  quantity: number;
  expiryDate: string | null;
  status: InventoryStatus;
  lastCheckedAt: string | null;
  /** Set only when flagged — links to the registry record behind the flag. */
  batchId: string | null;
  nsqReason: string | null;
  action: InventoryAction;
}

/** One parsed row from an uploaded CSV, before it is checked (P14). */
export interface BulkRow {
  rowNumber: number;
  batchNumber: string;
  drugName: string | null;
  manufacturer: string | null;
  quantity: number | null;
  /** Set when the row cannot be used. Checked rows never carry one. */
  error: string | null;
}

/** Outcome for one row after the registry lookup (P14). */
export interface BulkCheckResult {
  rowNumber: number;
  batchNumber: string;
  drugName: string | null;
  manufacturer: string | null;
  quantity: number | null;
  verdict: Verdict;
  batchId: string | null;
  nsqReason: string | null;
}

/** Top-line counts for the pharmacist dashboard (P12). */
export interface PharmacySummary {
  totalItems: number;
  flagged: number;
  unverified: number;
  lastFullCheckAt: string | null;
  registryUpdatedAt: string;
}

/** Distinct filter values for registry search (P11). */
export interface RegistryFacets {
  manufacturers: string[];
  reasons: string[];
  labs: string[];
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

/** Paginated registry search (P11). */
export interface SearchResults {
  results: BatchRecord[];
  total: number;
  page: number;
  limit: number;
}

/* ---------------------------------------------------------------------------
   P7 State B — risk context.
   Shapes follow docs/Round2_Response.md "Backend work this requires".
   That document specifies snake_case JSON; these are camelCase because the rest
   of the frontend is. The backend must serialise with a camelCase alias
   generator, OR we add a converter in client.ts. OPEN CONTRACT DECISION —
   settle it before the first real /scan/verify response.
   --------------------------------------------------------------------------- */

/** One prior alert against a manufacturer or drug. */
export interface ProfileAlert {
  batchId: string;
  date: string;
  drug: string;
  reason: string;
}

/** Zone 2. Counts and dates only — never a score or grade (Invariant I2a). */
export interface ManufacturerProfile {
  canonicalName: string;
  alertCount: number;
  periodMonths: number;
  drugsAffected: number;
  /** Newest first. */
  alerts: ProfileAlert[];
  coveredFrom: string;
  coveredTo: string;
}

/** Zone 3. */
export interface DrugProfile {
  canonicalName: string;
  alertCount: number;
  manufacturerCount: number;
  mostCommonReason: string | null;
  /** reason -> count */
  reasonDistribution: Record<string, number>;
  since: string;
}

/** Zone 1's quantified check line, and Zone 5's monitored count. */
export interface Coverage {
  totalBatchRecords: number;
  totalAlertsIngested: number;
  lastIngestDate: string;
  earliestAlertDate: string;
  monitoredBatchCount: number;
}

/**
 * Zone 4. Invariant I5: an observation with a confidence, never a
 * counterfeit/genuine determination. `outcome` deliberately avoids pass/fail
 * wording that would imply an authenticity verdict.
 */
export interface PackagingCheck {
  id: string;
  /** English wording from the backend. Used only when `id` has no translation. */
  label: string;
  outcome: 'consistent' | 'outside_tolerance' | 'not_assessed';
  confidence: number | null;
  /** English wording from the backend. Used only when `noteKey` is null. */
  note: string | null;
  /** Translation handle for `note`, resolved under `result.packaging.notes`. */
  noteKey: string | null;
  /** Interpolation values for `noteKey` — dates, a nearest name, a degree count. */
  noteParams: Record<string, string> | null;
}

export interface PackagingAnalysis {
  checks: PackagingCheck[];
  /** Measured accuracy, quoted inline for credibility. 0–1. */
  modelAccuracy: number | null;
  testSetSize: number | null;
}

/**
 * Response of POST /scan/verify and GET /scan/{id}.
 *
 * Invariant I1: `verdict` is a deterministic registry lookup. Nothing in
 * `packaging` may influence it — the fields are siblings, never inputs.
 */
export interface VerificationResult {
  id: string;
  verdict: Verdict;
  batchNumber: string;
  drugName: string | null;
  manufacturer: string | null;
  verifiedAt: string;
  /** Backs the "verified in 1.4s" line that evidences the <2s claim. */
  latencyMs: number;
  registryUpdatedAt: string;

  /** State A only. */
  matchedRecord: BatchRecord | null;
  /** State A only — plain-language gloss of the NSQ reason, in the user's language. */
  plainLanguageReason: string | null;

  /** State B only (zones 2–4). Null in states A and C. */
  manufacturerProfile: ManufacturerProfile | null;
  drugProfile: DrugProfile | null;
  coverage: Coverage | null;
  packaging: PackagingAnalysis | null;

  /** Zone 5. Automatic for signed-in users; a CTA for guests. */
  monitoring: {
    enrolled: boolean;
    monitoredBatchCount: number;
  };
}

/** Error shape thrown by the API client. Never contains a stack trace. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }

  /** True when the request failed because the user is not authenticated. */
  get isUnauthenticated(): boolean {
    return this.status === 401;
  }

  /** True when the browser could not reach the API at all. */
  get isOffline(): boolean {
    return this.status === 0;
  }
}

/**
 * One line of a bill, checked at the counter before the sale completes
 * (Round 2.1 feedback).
 */
export interface BillLine {
  lineNumber: number;
  batchNumber: string;
  drugName?: string | null;
  quantity?: number | null;
}

/**
 * Per-line verdicts plus the one number the till acts on.
 *
 * `recalledCount` exists so nobody has to interpret three verdict states under
 * time pressure. The other two counts are reported separately and never merged:
 * "we found no published alert" and "we could not look this up" are different
 * facts, and neither is a clearance (Invariant I2).
 */
export interface BillCheckResponse {
  lines: BulkCheckResult[];
  billReference: string | null;
  recalledCount: number;
  noAlertCount: number;
  notInRegistryCount: number;
  checkedAt: string;
  registryUpdatedAt: string | null;
}
