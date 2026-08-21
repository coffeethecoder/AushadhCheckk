/**
 * Shared response types.
 *
 * These mirror the backend Pydantic response models. When the backend changes a
 * response shape, change it here in the same PR.
 */

/** Invariant I2: exactly three verdict states. There is no "safe" state. */
export type Verdict = 'recalled' | 'no_alert_on_record' | 'not_in_registry';

export type Role = 'patient' | 'pharmacist' | 'admin';

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  language: string;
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
  /** Invariant I7: every record is traceable to its source document. */
  source: {
    pdfUrl: string;
    pageNumber: number;
    checksum: string;
  };
}

export interface RegistryStats {
  batchRecords: number;
  alerts: number;
  scansPerformed: number;
  batchesMonitored: number;
  /** ISO date the registry was last updated from a CDSCO ingest. */
  registryUpdatedAt: string;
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
