import { AlertTriangle, HelpCircle, Info } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { cn } from '../../lib/cn';
import type { Verdict } from '../../api/types';

/**
 * Zone 1. The single most consequential component in the product.
 *
 * Invariant I2: three states, and `no_alert_on_record` is amber and explicitly
 * non-certifying. Do not restyle it green, and do not soften the copy — that
 * wording is a deliberate safety decision (docs/Round2_Response.md).
 */
const STYLES: Record<Verdict, { wrap: string; icon: string }> = {
  recalled: {
    wrap: 'border-verdict-recalled-border bg-verdict-recalled-bg',
    icon: 'text-verdict-recalled',
  },
  no_alert_on_record: {
    wrap: 'border-verdict-no-alert-border bg-verdict-no-alert-bg',
    icon: 'text-verdict-no-alert',
  },
  not_in_registry: {
    wrap: 'border-verdict-not-in-registry-border bg-verdict-not-in-registry-bg',
    icon: 'text-verdict-not-in-registry',
  },
};

const ICONS: Record<Verdict, typeof AlertTriangle> = {
  recalled: AlertTriangle,
  no_alert_on_record: Info,
  not_in_registry: HelpCircle,
};

interface VerdictBannerProps {
  verdict: Verdict;
  title: string;
  /** Emphasised sentence. Used for "This is not a certification of safety." */
  emphasis?: string;
  body?: string;
  /** The quantified checked-against line. */
  checkedLine?: string;
}

export function VerdictBanner({ verdict, title, emphasis, body, checkedLine }: VerdictBannerProps) {
  const style = STYLES[verdict];
  const Icon = ICONS[verdict];

  return (
    <section
      // Screen readers must reach the verdict first and unambiguously (§7 a11y).
      role="status"
      aria-live="polite"
      className={cn('rounded-xl border p-5 sm:p-6 shadow-sm', style.wrap)}
    >
      <div className="flex items-start gap-3">
        <Icon aria-hidden className={cn('mt-0.5 size-6 shrink-0', style.icon)} />
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-brand-900 sm:text-2xl">{title}</h1>
          {emphasis && <p className="mt-2 font-semibold text-slate-900">{emphasis}</p>}
          {body && <p className="mt-2 text-sm text-slate-700 leading-relaxed">{body}</p>}
        </div>
      </div>

      {checkedLine && (
        <p className="mt-4 border-t border-black/5 pt-3 text-xs text-slate-600">{checkedLine}</p>
      )}
    </section>
  );
}

/** Small shared footer line: latency + registry freshness, on every state. */
export function VerdictMeta({
  latencyMs,
  registryUpdatedAt,
  formatDate,
}: {
  latencyMs: number;
  registryUpdatedAt: string;
  formatDate: (iso: string) => string;
}) {
  const { t } = useTranslation();
  return (
    <p className="text-xs text-slate-500">
      {t('result.common.verifiedIn', { seconds: (latencyMs / 1000).toFixed(1) })} ·{' '}
      {t('result.common.registryUpdated', { date: formatDate(registryUpdatedAt) })}
    </p>
  );
}
