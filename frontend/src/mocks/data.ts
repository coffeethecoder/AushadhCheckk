/**
 * Mock dataset for UI development, served by MSW (src/mocks/handlers.ts).
 *
 * DEV ONLY — the whole mocks/ directory is imported behind an
 * `import.meta.env.DEV && VITE_USE_MOCKS` guard and is absent from production
 * builds.
 *
 * The State B figures mirror the worked example in docs/Round2_Response.md so
 * the rendered page can be compared against the spec directly.
 *
 * DO NOT screenshot this for the deck. Round 2 asked for measured numbers;
 * presenting mock output as a result is the exact overclaim the evidence slide
 * exists to avoid.
 */
import type {
  BatchRecord,
  Coverage,
  DrugProfile,
  ManufacturerProfile,
  PackagingAnalysis,
  RegistryStats,
  Role,
  ScanHistoryItem,
  User,
  VerificationResult,
} from '../api/types';
import type { AuditEntry, ReviewItem } from '../api/admin';
import type { UserAlert } from '../api/alerts';
import type { InventoryItem, PharmacySummary } from '../api/types';
import type { ScanSummary } from '../api/scan';

const REGISTRY_UPDATED = '2026-08-12T00:00:00Z';

export const COVERAGE: Coverage = {
  totalBatchRecords: 14320,
  totalAlertsIngested: 38,
  lastIngestDate: REGISTRY_UPDATED,
  earliestAlertDate: '2023-01-01T00:00:00Z',
  monitoredBatchCount: 2847,
};

export const REGISTRY_STATS: RegistryStats = {
  batchRecords: COVERAGE.totalBatchRecords,
  alerts: COVERAGE.totalAlertsIngested,
  scansPerformed: 9142,
  batchesMonitored: COVERAGE.monitoredBatchCount,
  registryUpdatedAt: REGISTRY_UPDATED,
};

function source(page: number, method: 'deterministic' | 'llm_fallback' = 'deterministic') {
  return {
    pdfUrl: 'https://cdsco.gov.in/opencms/opencms/en/Drug-Alert/',
    pageNumber: page,
    checksum: 'sha256:9f2c4a1e77b0d38e5a6c19be4d02f7318ca5be91d7460fa2c83e15d9b6470a2c',
    ingestedAt: REGISTRY_UPDATED,
    extractionMethod: method,
  };
}

/** Recently published alerts — the public feed on P1. */
export const RECENT_ALERTS: BatchRecord[] = [
  {
    id: 'b-1',
    drugName: 'Amoxicillin 500mg',
    batchNumber: 'AMX5678',
    manufacturer: 'Medcure Pharma Ltd',
    labelClaim: 'Amoxicillin Trihydrate IP eq. to Amoxicillin 500mg',
    nsqReason: 'Failed dissolution test',
    testingLab: 'Central Drugs Laboratory, Kolkata',
    alertPublishedAt: '2026-08-04T00:00:00Z',
    source: source(4),
    adminVerified: false,
  },
  {
    id: 'b-2',
    drugName: 'Pantoprazole 40mg',
    batchNumber: 'PNT2210',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    labelClaim: 'Pantoprazole Sodium Sesquihydrate IP eq. to Pantoprazole 40mg',
    nsqReason: 'Assay out of specification',
    testingLab: 'Central Drugs Testing Laboratory, Mumbai',
    alertPublishedAt: '2026-07-22T00:00:00Z',
    source: source(2),
    adminVerified: false,
  },
  {
    id: 'b-3',
    drugName: 'Metformin 500mg',
    batchNumber: 'MET9931',
    manufacturer: 'Zenith Pharma Pvt Ltd',
    labelClaim: 'Metformin Hydrochloride IP 500mg',
    nsqReason: 'Description / appearance',
    testingLab: 'Regional Drugs Testing Laboratory, Chandigarh',
    alertPublishedAt: '2026-07-09T00:00:00Z',
    // Extracted by the LLM fallback, so it carries a human review (I3).
    source: source(7, 'llm_fallback'),
    adminVerified: true,
  },
  {
    id: 'b-4',
    drugName: 'Cetirizine 10mg',
    batchNumber: 'CTZ3344',
    manufacturer: 'Aarogya Labs Ltd',
    labelClaim: 'Cetirizine Hydrochloride IP 10mg',
    nsqReason: 'Uniformity of content',
    testingLab: 'Central Drugs Laboratory, Kolkata',
    alertPublishedAt: '2026-06-28T00:00:00Z',
    source: source(3),
    adminVerified: false,
  },
  {
    id: 'b-5',
    drugName: 'Ibuprofen 400mg',
    batchNumber: 'IBU8876',
    manufacturer: 'Medcure Pharma Ltd',
    labelClaim: 'Ibuprofen IP 400mg',
    nsqReason: 'Failed disintegration test',
    testingLab: 'Central Drugs Testing Laboratory, Chennai',
    alertPublishedAt: '2026-06-11T00:00:00Z',
    source: source(5),
    adminVerified: false,
  },
];

/**
 * The wider registry, so search and filtering are actually observable. The
 * landing feed and P10's "related" list read from the same array.
 *
 * Findings use real CDSCO NSQ vocabulary rather than invented labels.
 */
const MORE_RECORDS: BatchRecord[] = [
  {
    id: 'b-6',
    drugName: 'Azithromycin 500mg',
    batchNumber: 'AZT2233',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    labelClaim: 'Azithromycin Dihydrate IP eq. to Azithromycin 500mg',
    nsqReason: 'Assay out of specification',
    testingLab: 'Central Drugs Testing Laboratory, Mumbai',
    alertPublishedAt: '2026-05-30T00:00:00Z',
    source: source(2),
    adminVerified: false,
  },
  {
    id: 'b-7',
    drugName: 'Paracetamol 650mg',
    batchNumber: 'PCT5023',
    manufacturer: 'Aarogya Labs Ltd',
    labelClaim: 'Paracetamol IP 650mg',
    nsqReason: 'Failed dissolution test',
    testingLab: 'Central Drugs Laboratory, Kolkata',
    alertPublishedAt: '2026-05-12T00:00:00Z',
    source: source(6),
    adminVerified: false,
  },
  {
    id: 'b-8',
    drugName: 'Ranitidine 150mg',
    batchNumber: 'RNT7781',
    manufacturer: 'Zenith Pharma Pvt Ltd',
    labelClaim: 'Ranitidine Hydrochloride IP eq. to Ranitidine 150mg',
    nsqReason: 'Related substances / impurities',
    testingLab: 'Central Drug Testing Laboratory, Hyderabad',
    alertPublishedAt: '2026-04-18T00:00:00Z',
    source: source(9, 'llm_fallback'),
    adminVerified: true,
  },
  {
    id: 'b-9',
    drugName: 'Amoxicillin 250mg',
    batchNumber: 'AMX1102',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    labelClaim: 'Amoxicillin Trihydrate IP eq. to Amoxicillin 250mg',
    nsqReason: 'Failed dissolution test',
    testingLab: 'Central Drugs Testing Laboratory, Chennai',
    alertPublishedAt: '2026-03-27T00:00:00Z',
    source: source(3),
    adminVerified: false,
  },
  {
    id: 'b-10',
    drugName: 'Ciprofloxacin 500mg',
    batchNumber: 'CIP5001',
    manufacturer: 'BioGen Pharma Ltd',
    labelClaim: 'Ciprofloxacin Hydrochloride IP eq. to Ciprofloxacin 500mg',
    nsqReason: 'Uniformity of content',
    testingLab: 'Regional Drugs Testing Laboratory, Chandigarh',
    alertPublishedAt: '2026-03-05T00:00:00Z',
    source: source(4),
    adminVerified: false,
  },
  {
    id: 'b-11',
    drugName: 'Pantoprazole 40mg',
    batchNumber: 'PNT9014',
    manufacturer: 'Medcure Pharma Ltd',
    labelClaim: 'Pantoprazole Sodium Sesquihydrate IP eq. to Pantoprazole 40mg',
    nsqReason: 'Water content / loss on drying',
    testingLab: 'Central Drugs Laboratory, Kolkata',
    alertPublishedAt: '2026-02-14T00:00:00Z',
    source: source(8),
    adminVerified: false,
  },
  {
    id: 'b-12',
    drugName: 'Metformin 1000mg',
    batchNumber: 'MET4420',
    manufacturer: 'BioGen Pharma Ltd',
    labelClaim: 'Metformin Hydrochloride IP 1000mg',
    nsqReason: 'Failed disintegration test',
    testingLab: 'Central Drugs Testing Laboratory, Mumbai',
    alertPublishedAt: '2026-01-22T00:00:00Z',
    source: source(5),
    adminVerified: false,
  },
  {
    id: 'b-13',
    drugName: 'Cetirizine 10mg',
    batchNumber: 'CTZ8890',
    manufacturer: 'Aarogya Labs Ltd',
    labelClaim: 'Cetirizine Hydrochloride IP 10mg',
    nsqReason: 'Description / appearance',
    testingLab: 'Central Drug Testing Laboratory, Hyderabad',
    alertPublishedAt: '2025-12-09T00:00:00Z',
    source: source(7),
    adminVerified: false,
  },
  {
    id: 'b-14',
    drugName: 'Ibuprofen 200mg',
    batchNumber: 'IBU3345',
    manufacturer: 'Zenith Pharma Pvt Ltd',
    labelClaim: 'Ibuprofen IP 200mg',
    nsqReason: 'pH out of specification',
    testingLab: 'Regional Drugs Testing Laboratory, Chandigarh',
    alertPublishedAt: '2025-11-18T00:00:00Z',
    source: source(2),
    adminVerified: false,
  },
];

/** Everything in the registry, newest first. Search reads from here. */
export const ALL_RECORDS: BatchRecord[] = [...RECENT_ALERTS, ...MORE_RECORDS].sort((a, b) =>
  b.alertPublishedAt.localeCompare(a.alertPublishedAt),
);

/**
 * Distinct filter values, derived from the registry rather than hard-coded.
 * The real endpoint computes these on ingest and caches them.
 */
export const FACETS = {
  manufacturers: [...new Set(ALL_RECORDS.map((r) => r.manufacturer))].sort((a, b) =>
    a.localeCompare(b),
  ),
  reasons: [...new Set(ALL_RECORDS.map((r) => r.nsqReason))].sort((a, b) => a.localeCompare(b)),
  labs: [
    ...new Set(ALL_RECORDS.map((r) => r.testingLab).filter((x): x is string => x !== null)),
  ].sort((a, b) => a.localeCompare(b)),
};

const SUN_PROFILE: ManufacturerProfile = {
  canonicalName: 'Sun Pharmaceutical Industries Ltd',
  alertCount: 4,
  periodMonths: 24,
  drugsAffected: 3,
  coveredFrom: '2024-08-01T00:00:00Z',
  coveredTo: REGISTRY_UPDATED,
  alerts: [
    {
      batchId: 'b-1',
      date: '2026-03-01T00:00:00Z',
      drug: 'Amoxicillin 500mg',
      reason: 'failed dissolution',
    },
    {
      batchId: 'b-2',
      date: '2025-11-01T00:00:00Z',
      drug: 'Pantoprazole 40mg',
      reason: 'assay out of specification',
    },
    {
      batchId: 'b-3',
      date: '2025-08-01T00:00:00Z',
      drug: 'Amoxicillin 250mg',
      reason: 'failed dissolution',
    },
    {
      batchId: 'b-4',
      date: '2025-02-01T00:00:00Z',
      drug: 'Metformin 500mg',
      reason: 'description / appearance',
    },
  ],
};

/** Zero alerts is itself a signal — this exercises that branch of Zone 2. */
const CLEAN_PROFILE: ManufacturerProfile = {
  canonicalName: 'Himalaya Wellness Company',
  alertCount: 0,
  periodMonths: 24,
  drugsAffected: 0,
  coveredFrom: '2024-08-01T00:00:00Z',
  coveredTo: REGISTRY_UPDATED,
  alerts: [],
};

const PARACETAMOL_PROFILE: DrugProfile = {
  canonicalName: 'Paracetamol 500mg IP',
  alertCount: 11,
  manufacturerCount: 6,
  mostCommonReason: 'failed dissolution test',
  reasonDistribution: {
    'failed dissolution test': 7,
    'assay out of specification': 3,
    'description / appearance': 1,
  },
  since: '2023-01-01T00:00:00Z',
};

const VITAMIN_PROFILE: DrugProfile = {
  canonicalName: 'Vitamin D3 60000 IU',
  alertCount: 0,
  manufacturerCount: 0,
  mostCommonReason: null,
  reasonDistribution: {},
  since: '2023-01-01T00:00:00Z',
};

/**
 * Mirrors what `PackagingService` actually emits — the same check ids, so the
 * mock exercises the same translation lookups as a real scan.
 *
 * `modelAccuracy` and `testSetSize` are null on purpose. These checks are
 * deterministic text comparisons with no model behind them, so there is no
 * accuracy to quote; the fixture used to carry an invented 91.2%, which would
 * have put a number on screen that nobody could explain if asked.
 */
const PACKAGING_MIXED: PackagingAnalysis = {
  modelAccuracy: null,
  testSetSize: null,
  checks: [
    {
      id: 'date_order',
      label: 'Expiry date falls after the manufacturing date',
      outcome: 'consistent',
      confidence: 0.95,
      note: null,
      noteKey: null,
      noteParams: null,
    },
    {
      id: 'expiry_passed',
      label: 'Printed expiry date has not passed',
      outcome: 'consistent',
      confidence: 0.95,
      note: null,
      noteKey: null,
      noteParams: null,
    },
    {
      id: 'batch_on_label',
      label: 'Batch number appears on the strip',
      outcome: 'consistent',
      confidence: 0.85,
      note: null,
      noteKey: null,
      noteParams: null,
    },
    {
      id: 'drug_name_known',
      label: 'Medicine name matches one CDSCO has published about',
      outcome: 'consistent',
      confidence: 0.96,
      note: null,
      noteKey: null,
      noteParams: null,
    },
    {
      id: 'print_alignment',
      label: 'Printed text lines share a consistent baseline',
      outcome: 'outside_tolerance',
      confidence: 0.5,
      note: 'Text lines vary in angle by about 11 degrees.',
      noteKey: 'alignmentSpread',
      noteParams: { degrees: '11' },
    },
    {
      id: 'licence_marker',
      label: 'Manufacturing licence found on the strip',
      outcome: 'not_assessed',
      confidence: null,
      note: 'Not found in the text read — often just unclear print.',
      noteKey: 'markerNotFound',
      noteParams: null,
    },
  ],
};

/**
 * Scans keyed by id. Reachable directly at /scan/result/<id>:
 *   scan-recalled    State A
 *   scan-no-alert    State B, manufacturer with history
 *   scan-no-alert-2  State B, manufacturer with zero alerts + no packaging run
 *   scan-unmatched   State C
 */
export const SCANS: Record<string, VerificationResult> = {
  'scan-recalled': {
    id: 'scan-recalled',
    verdict: 'recalled',
    batchNumber: 'AMX5678',
    drugName: 'Amoxicillin 500mg',
    manufacturer: 'Medcure Pharma Ltd',
    verifiedAt: '2026-08-11T09:30:00Z',
    latencyMs: 1180,
    registryUpdatedAt: REGISTRY_UPDATED,
    matchedRecord: RECENT_ALERTS[0] ?? null,
    plainLanguageReason:
      'The tablet did not release its active ingredient at the expected rate in laboratory testing, so it may not work as intended.',
    manufacturerProfile: null,
    drugProfile: null,
    coverage: COVERAGE,
    packaging: null,
    monitoring: { enrolled: true, monitoredBatchCount: COVERAGE.monitoredBatchCount },
  },
  'scan-no-alert': {
    id: 'scan-no-alert',
    verdict: 'no_alert_on_record',
    batchNumber: 'ABC1234',
    drugName: 'Paracetamol 500mg IP',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    verifiedAt: '2026-08-12T10:05:00Z',
    latencyMs: 1400,
    registryUpdatedAt: REGISTRY_UPDATED,
    matchedRecord: null,
    plainLanguageReason: null,
    manufacturerProfile: SUN_PROFILE,
    drugProfile: PARACETAMOL_PROFILE,
    coverage: COVERAGE,
    packaging: PACKAGING_MIXED,
    monitoring: { enrolled: false, monitoredBatchCount: COVERAGE.monitoredBatchCount },
  },
  'scan-no-alert-2': {
    id: 'scan-no-alert-2',
    verdict: 'no_alert_on_record',
    batchNumber: 'VD3-7781',
    drugName: 'Vitamin D3 60000 IU',
    manufacturer: 'Himalaya Wellness Company',
    verifiedAt: '2026-08-10T16:40:00Z',
    latencyMs: 980,
    registryUpdatedAt: REGISTRY_UPDATED,
    matchedRecord: null,
    plainLanguageReason: null,
    manufacturerProfile: CLEAN_PROFILE,
    drugProfile: VITAMIN_PROFILE,
    coverage: COVERAGE,
    // Manual entry: no photo, so no packaging checks ran.
    packaging: null,
    monitoring: { enrolled: true, monitoredBatchCount: COVERAGE.monitoredBatchCount },
  },
  'scan-unmatched': {
    id: 'scan-unmatched',
    verdict: 'not_in_registry',
    batchNumber: 'XQ-99',
    drugName: null,
    manufacturer: null,
    verifiedAt: '2026-08-09T12:15:00Z',
    latencyMs: 860,
    registryUpdatedAt: REGISTRY_UPDATED,
    matchedRecord: null,
    plainLanguageReason: null,
    manufacturerProfile: null,
    drugProfile: null,
    coverage: COVERAGE,
    packaging: null,
    monitoring: { enrolled: false, monitoredBatchCount: COVERAGE.monitoredBatchCount },
  },
};

export const SCAN_HISTORY: ScanHistoryItem[] = Object.values(SCANS)
  .map((scan) => ({
    id: scan.id,
    verdict: scan.verdict,
    batchNumber: scan.batchNumber,
    drugName: scan.drugName,
    manufacturer: scan.manufacturer,
    verifiedAt: scan.verifiedAt,
  }))
  .sort((a, b) => b.verifiedAt.localeCompare(a.verifiedAt));

export const SCAN_SUMMARY: ScanSummary = {
  totalScans: 24,
  withPublishedAlert: 2,
  noAlertOnRecord: 19,
  notMatched: 3,
  monitoredBatches: 21,
};

/** Backward channel: batches the user scanned that were flagged afterwards. */
export const USER_ALERTS: UserAlert[] = [
  {
    id: 'a-1',
    scanId: 'scan-recalled',
    batchId: 'b-1',
    drugName: 'Amoxicillin 500mg',
    batchNumber: 'AMX5678',
    manufacturer: 'Medcure Pharma Ltd',
    nsqReason: 'Failed dissolution test',
    alertPublishedAt: '2026-08-04T00:00:00Z',
    notifiedAt: '2026-08-04T09:30:00Z',
    read: false,
  },
  {
    id: 'a-2',
    scanId: 'scan-no-alert-2',
    batchId: 'b-5',
    drugName: 'Ibuprofen 400mg',
    batchNumber: 'IBU8876',
    manufacturer: 'Medcure Pharma Ltd',
    nsqReason: 'Failed disintegration test',
    alertPublishedAt: '2026-06-11T00:00:00Z',
    notifiedAt: '2026-06-11T16:05:00Z',
    read: true,
  },
];

const NAMES: Record<Role, string> = {
  patient: 'Rohan Verma',
  pharmacist: 'PharmaCare Chemists',
  admin: 'Admin User',
};

/** Mutated by the mock PATCH /auth/me so settings changes actually persist. */
export const userOverrides: Record<string, Partial<User>> = {};

export function mockUser(role: Role): User {
  return {
    id: `mock-${role}`,
    name: NAMES[role],
    email: `${role}@example.invalid`,
    role,
    language: 'en',
    notifications: { email: true, sms: false },
    pharmacy:
      role === 'pharmacist'
        ? {
            name: 'PharmaCare Chemists',
            licenseNumber: 'MH-20B-114227',
            address: '14 Station Road, Nashik, Maharashtra 422101',
          }
        : null,
    ...userOverrides[role],
  };
}

/* ---------------------------------------------------------------------------
   Pharmacist inventory (P12–P15)
   --------------------------------------------------------------------------- */

/**
 * Stock for the demo pharmacy. Three of these are flagged, which is what makes
 * the dashboard worth opening — the rest exercise the unverified and
 * no-alert branches.
 */
export const INVENTORY: InventoryItem[] = [
  {
    id: 'inv-1',
    drugName: 'Amoxicillin 500mg',
    batchNumber: 'AMX5678',
    manufacturer: 'Medcure Pharma Ltd',
    quantity: 240,
    expiryDate: '2027-01-31',
    status: 'flagged',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: 'b-1',
    nsqReason: 'Failed dissolution test',
    action: 'none',
  },
  {
    id: 'inv-2',
    drugName: 'Ibuprofen 400mg',
    batchNumber: 'IBU8876',
    manufacturer: 'Medcure Pharma Ltd',
    quantity: 80,
    expiryDate: '2026-09-15',
    status: 'flagged',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: 'b-5',
    nsqReason: 'Failed disintegration test',
    action: 'quarantined',
  },
  {
    id: 'inv-3',
    drugName: 'Pantoprazole 40mg',
    batchNumber: 'PNT2210',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    quantity: 150,
    expiryDate: '2027-06-30',
    status: 'flagged',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: 'b-2',
    nsqReason: 'Assay out of specification',
    action: 'returned',
  },
  {
    id: 'inv-4',
    drugName: 'Paracetamol 500mg IP',
    batchNumber: 'PCT1190',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    quantity: 500,
    expiryDate: '2028-03-31',
    status: 'no_alert_on_record',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: null,
    nsqReason: null,
    action: 'none',
  },
  {
    id: 'inv-5',
    drugName: 'Cetirizine 10mg',
    batchNumber: 'CTZ7712',
    manufacturer: 'Aarogya Labs Ltd',
    quantity: 300,
    expiryDate: '2027-11-30',
    status: 'no_alert_on_record',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: null,
    nsqReason: null,
    action: 'none',
  },
  {
    id: 'inv-6',
    drugName: 'Azithromycin 500mg',
    batchNumber: 'AZT9931',
    manufacturer: 'Sun Pharmaceutical Industries Ltd',
    quantity: 120,
    expiryDate: '2027-04-30',
    status: 'unverified',
    lastCheckedAt: null,
    batchId: null,
    nsqReason: null,
    action: 'none',
  },
  {
    id: 'inv-7',
    drugName: 'Metformin 500mg',
    batchNumber: 'MET2204',
    manufacturer: 'Zenith Pharma Pvt Ltd',
    quantity: 400,
    expiryDate: '2028-01-31',
    status: 'unverified',
    lastCheckedAt: null,
    batchId: null,
    nsqReason: null,
    action: 'none',
  },
  {
    id: 'inv-8',
    drugName: 'Vitamin D3 60000 IU',
    batchNumber: 'VD3-4410',
    manufacturer: 'Himalaya Wellness Company',
    quantity: 60,
    expiryDate: '2027-08-31',
    status: 'no_alert_on_record',
    lastCheckedAt: '2026-08-12T08:00:00Z',
    batchId: null,
    nsqReason: null,
    action: 'none',
  },
];

export const PHARMACY_SUMMARY: PharmacySummary = {
  totalItems: INVENTORY.reduce((sum, item) => sum + item.quantity, 0),
  flagged: INVENTORY.filter((item) => item.status === 'flagged').length,
  unverified: INVENTORY.filter((item) => item.status === 'unverified').length,
  lastFullCheckAt: '2026-08-12T08:00:00Z',
  registryUpdatedAt: REGISTRY_UPDATED,
};

/** Manufacturers this pharmacy actually stocks — used to filter the alert feed. */
const STOCKED = new Set(INVENTORY.map((item) => item.manufacturer));

export const RELEVANT_ALERTS = ALL_RECORDS.filter((record) => STOCKED.has(record.manufacturer));

/* --------------------------- admin review queue --------------------------- */

/**
 * Rows waiting on a human before they can reach the registry (Invariant I3).
 *
 * One of them is an LLM-extracted row at high confidence, because that is the
 * case worth seeing on screen: confidence is not what decides whether a row is
 * trusted.
 */
export const REVIEW_QUEUE: ReviewItem[] = [
  {
    id: 'rq-1',
    ingestRun: 'CDSCO-2026-08-R14',
    sourcePdf: 'NSQ_Alert_Aug2026.pdf',
    page: 3,
    failureReason: 'llm_extracted' as const,
    extraction: 'llm_fallback' as const,
    confidence: 0.94,
    status: 'pending' as const,
    rejectReason: null,
    resolvedVia: null,
    resolvedAt: null,
    committedAlertId: null,
    draft: {
      drugName: 'Ciprofloxacin Tablets IP 500mg',
      batchNo: 'CFX/22B/O091',
      manufacturer: 'Zenex Pharma Ltd., Baddi, HP',
      alertType: 'NSQ - Assay failure',
      authority: 'CDL Kolkata',
      month: 'Aug 2026',
    },
    raw: [
      '3.  Drg Name: Ciprofloxacin Tab IP 500mg',
      '    Batch No: CFX/22B/O091  (mfd 04/2025)',
      '    Mfr: Zenex Pharma Ltd., Baddi, HP',
      '    Reason: Assay 87.2% (fails IP limit 90-110%)',
    ],
    createdAt: '2026-08-12T09:00:00Z',
  },
  {
    id: 'rq-2',
    ingestRun: 'CDSCO-2026-08-R14',
    sourcePdf: 'NSQ_Alert_Aug2026.pdf',
    page: 4,
    failureReason: 'missing_field' as const,
    extraction: 'deterministic' as const,
    confidence: null,
    status: 'pending' as const,
    rejectReason: null,
    resolvedVia: null,
    resolvedAt: null,
    committedAlertId: null,
    draft: {
      drugName: 'Metformin HCl 500mg',
      batchNo: 'MET8891',
      manufacturer: '',
      alertType: 'NSQ - Dissolution',
      authority: 'CDTL Chennai',
      month: 'Aug 2026',
    },
    raw: ['4.  Drg Name: Metformin HCl 500mg', '    Batch No: MET8891', '    Mfr: [unreadable]'],
    createdAt: '2026-08-12T09:01:00Z',
  },
];

/** Immutable record of privileged actions (§3.11). */
export const AUDIT_TRAIL: AuditEntry[] = [
  {
    id: 'au-1',
    actorId: 'admin-1',
    actorRole: 'admin',
    action: 'review.approve',
    entityType: 'review_queue_item',
    entityId: 'rq-0',
    note: 'Committed to registry',
    createdAt: '2026-08-12T08:40:00Z',
  },
];
