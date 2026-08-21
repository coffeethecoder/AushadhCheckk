/** Auth endpoints. Tokens live in httpOnly cookies — nothing is stored here. */
import { request } from './client';
import type { Role, User } from './types';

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
