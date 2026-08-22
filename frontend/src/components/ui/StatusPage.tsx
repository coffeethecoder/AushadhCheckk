import type { ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';
import { cn } from '../../lib/cn';

/**
 * Shared shell for the P22 utility pages.
 *
 * Tone matters here. A 404 is not an alarm — it is slate. Only a genuine failure
 * gets a warning colour, and nothing is ever green (Invariant I2): a status page
 * must never read as reassurance about a medicine.
 */
type Tone = 'neutral' | 'warning' | 'error';

const TONES: Record<Tone, { wrap: string; icon: string }> = {
  neutral: { wrap: 'border-slate-200 bg-white', icon: 'text-slate-400' },
  warning: {
    wrap: 'border-verdict-no-alert-border bg-verdict-no-alert-bg',
    icon: 'text-verdict-no-alert',
  },
  error: {
    wrap: 'border-verdict-recalled-border bg-verdict-recalled-bg',
    icon: 'text-verdict-recalled',
  },
};

export function StatusPage({
  icon: Icon,
  code,
  title,
  body,
  tone = 'neutral',
  actions,
  children,
}: {
  icon: LucideIcon;
  /** Optional big status number, e.g. 404. */
  code?: string;
  title: string;
  body: string;
  tone?: Tone;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  const style = TONES[tone];

  return (
    <div className="mx-auto max-w-xl px-4 py-12 sm:px-6 sm:py-16">
      <div className={cn('rounded-xl border p-6 sm:p-8', style.wrap)}>
        <Icon aria-hidden className={cn('size-8', style.icon)} />

        {code && (
          <p className="mt-4 text-4xl font-semibold tabular-nums tracking-tight text-brand-900">
            {code}
          </p>
        )}

        <h1 className={cn('text-lg font-semibold text-brand-900', code ? 'mt-1' : 'mt-4')}>
          {title}
        </h1>
        <p className="mt-2 text-sm text-slate-700">{body}</p>

        {actions && <div className="mt-6 flex flex-wrap gap-2">{actions}</div>}
      </div>

      {children}
    </div>
  );
}
