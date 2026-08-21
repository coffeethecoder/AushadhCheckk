import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';
import type { Verdict } from '../../api/types';

/**
 * Verdict is the primary tone. There is no `success` tone and nothing green:
 * `no_alert_on_record` is amber and must never read as an all-clear (I2).
 */
type Tone = Verdict | 'neutral' | 'info';

const TONES: Record<Tone, string> = {
  recalled: 'bg-verdict-recalled-bg text-verdict-recalled ring-verdict-recalled-border',
  no_alert_on_record: 'bg-verdict-no-alert-bg text-verdict-no-alert ring-verdict-no-alert-border',
  not_in_registry:
    'bg-verdict-not-in-registry-bg text-verdict-not-in-registry ring-verdict-not-in-registry-border',
  neutral: 'bg-slate-100 text-slate-700 ring-slate-200',
  info: 'bg-brand-50 text-info ring-brand-100',
};

interface BadgeProps {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}

export function Badge({ tone = 'neutral', children, className }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset',
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
