/** Auth endpoints. Tokens live in httpOnly cookies — nothing is stored here. */
import { request } from './client';
import type { NotificationPreferences, PharmacyDetails, Role, User } from './types';

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
  language: string;
  /**
   * Patient or pharmacist only. The server never accepts a role of `admin` from
   * client input (CLAUDE.md §3.2) — this type documents that boundary.
   */
  role: Exclude<Role, 'admin'>;
  pharmacyName?: string;
  drugLicenseNumber?: string;
  pharmacyAddress?: string;
}

/** Current session. Throws ApiError(401) when not signed in. */
export function me(): Promise<User> {
  return request<User>('/auth/me');
}

export function login(payload: LoginPayload): Promise<User> {
  return request<User>('/auth/login', { method: 'POST', body: payload });
}

export function register(payload: RegisterPayload): Promise<User> {
  return request<User>('/auth/register', { method: 'POST', body: payload });
}

/** Server-side refresh-token invalidation. Clearing cookies alone is not logout. */
export function logout(): Promise<void> {
  return request<void>('/auth/logout', { method: 'POST' });
}

export interface ProfilePatch {
  name?: string;
  language?: string;
  notifications?: NotificationPreferences;
  pharmacy?: PharmacyDetails;
}

/** Profile, language and notification preferences (§5). */
export function updateProfile(patch: ProfilePatch): Promise<User> {
  return request<User>('/auth/me', { method: 'PATCH', body: patch });
}

/**
 * Change password while signed in. Requires the current password — otherwise a
 * hijacked session could lock the real owner out silently.
 *
 * NEW ENDPOINT, not in the §5 list.
 */
export function changePassword(payload: {
  currentPassword: string;
  newPassword: string;
}): Promise<void> {
  return request<void>('/auth/change-password', { method: 'POST', body: payload });
}

/**
 * Request a reset link. ALWAYS resolves, whatever the email — responding
 * differently for a known address is an account-enumeration oracle (§3.1).
 *
 * NEW ENDPOINT, not in the §5 list.
 */
export function forgotPassword(email: string): Promise<void> {
  return request<void>('/auth/forgot-password', { method: 'POST', body: { email } });
}

/**
 * Complete a reset. The token is single-use, 15-minute expiry, and invalidated
 * on use and on any password change (§3.1).
 *
 * NEW ENDPOINT, not in the §5 list.
 */
export function resetPassword(payload: { token: string; password: string }): Promise<void> {
  return request<void>('/auth/reset-password', { method: 'POST', body: payload });
}

/** DPDP data export (§3.9). Returns everything held about the account. */
export function exportData(): Promise<unknown> {
  return request<unknown>('/account/export');
}

/**
 * DPDP account deletion (§3.9). Requires the password: this is irreversible and
 * it silently ends monitoring on every batch the user has scanned.
 */
export function deleteAccount(password: string): Promise<void> {
  return request<void>('/account', { method: 'DELETE', body: { password } });
}
