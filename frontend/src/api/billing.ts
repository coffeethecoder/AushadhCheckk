/**
 * Point-of-sale bill check (Round 2.1 feedback).
 *
 * Pharmacist-only, enforced server-side. The verdict comes from the same
 * registry lookup as every scan — this endpoint reshapes a bill, it does not
 * decide anything (Invariant I1).
 */
import type { BillCheckResponse, BillLine } from './types';
import { request } from './client';

export function checkBill(lines: BillLine[], billReference?: string): Promise<BillCheckResponse> {
  return request<BillCheckResponse>('/pharmacy/bill/check', {
    method: 'POST',
    body: { lines, billReference: billReference || null },
  });
}
