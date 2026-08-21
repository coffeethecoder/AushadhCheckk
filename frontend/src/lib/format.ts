/** Shared formatters. Locale-aware, India-first. */

export function formatCount(value: number): string {
  return new Intl.NumberFormat('en-IN').format(value);
}

export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium' }).format(date);
}

/** "Mar 2026" — used in the manufacturer alert list. */
export function formatMonthYear(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', { month: 'short', year: 'numeric' }).format(date);
}

/** 0.912 -> "91.2" */
export function formatPercent(fraction: number, digits = 1): string {
  return (fraction * 100).toFixed(digits);
}
