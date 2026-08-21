/**
 * Tailwind-aware className merge. Not in the §1 tree; added because conditional
 * classes need conflict resolution (later utilities must win).
 */
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
