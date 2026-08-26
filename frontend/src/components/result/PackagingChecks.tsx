import { AlertTriangle, Check, Minus } from 'lucide-react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Card, CardTitle } from '../ui/Card';
import { formatPercent } from '../../lib/format';
import type { PackagingAnalysis, PackagingCheck } from '../../api/types';

/**
 * Zone 4 — where the CV output surfaces.
 *
 * Invariant I5: observations with confidence, NEVER a counterfeit or genuine
 * determination. Show all checks, consistent and not — a list of what was
 * examined is a legitimate statement; a verdict on authenticity is not.
 *
 * The tick here marks "consistent with reference", not "safe". It is
 * deliberately slate, not green — nothing in this product signals safety by
 * colour (Invariant I2).
 */
const OUTCOME: Record<
  PackagingCheck['outcome'],
  { icon: typeof Check; className: string; labelKey: string }
> = {
  consistent: {
    icon: Check,
    className: 'text-slate-600',
    labelKey: 'result.packaging.outcomeConsistent',
  },
  outside_tolerance: {
    icon: AlertTriangle,
    className: 'text-verdict-no-alert',
    labelKey: 'result.packaging.outcomeOutside',
  },
  not_assessed: {
    icon: Minus,
    className: 'text-slate-400',
    labelKey: 'result.packaging.outcomeNotAssessed',
  },
};

/**
 * Resolve a check's wording into the reader's language.
 *
 * The backend composes these strings, so it sends a stable key alongside the
 * English text and the copy lives here with the rest of the translations. The
 * English falls back in for a check stored before its key existed — packaging
 * observations are replayed from the scan row, so old rows outlive new code.
 */
function checkLabel(t: TFunction, check: PackagingCheck): string {
  const key = `result.packaging.checks.${check.id}`;
  const translated = t(key, { defaultValue: '' });
  return translated || check.label;
}

function checkNote(t: TFunction, check: PackagingCheck): string | null {
  if (!check.noteKey) return check.note;
  const key = `result.packaging.notes.${check.noteKey}`;
  const translated = t(key, { ...(check.noteParams ?? {}), defaultValue: '' });
  return translated || check.note;
}

export function PackagingChecks({ analysis }: { analysis: PackagingAnalysis | null }) {
  const { t } = useTranslation();

  if (!analysis || analysis.checks.length === 0) {
    return (
      <Card>
        <CardTitle>{t('result.packaging.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-600">{t('result.packaging.unavailable')}</p>
      </Card>
    );
  }

  const assessed = analysis.checks.filter((check) => check.outcome !== 'not_assessed');
  const consistent = assessed.filter((check) => check.outcome === 'consistent');

  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <CardTitle>{t('result.packaging.title')}</CardTitle>
        <span className="text-sm text-slate-600">
          {t('result.packaging.summary', {
            passed: consistent.length,
            total: assessed.length,
          })}
        </span>
      </div>

      <ul className="mt-4 space-y-2.5">
        {analysis.checks.map((check) => {
          const outcome = OUTCOME[check.outcome];
          const Icon = outcome.icon;
          const note = checkNote(t, check);
          return (
            <li key={check.id} className="flex items-start gap-2.5 text-sm">
              <Icon aria-hidden className={`mt-0.5 size-4 shrink-0 ${outcome.className}`} />
              <span className="min-w-0">
                <span className="text-slate-800">{checkLabel(t, check)}</span>
                <span className="sr-only"> — {t(outcome.labelKey)}</span>
                {note && <span className="block text-xs text-slate-500">{note}</span>}
                {check.confidence !== null && (
                  <span className="block text-xs text-slate-500">
                    {t('result.packaging.confidence', {
                      value: formatPercent(check.confidence, 0),
                    })}
                  </span>
                )}
              </span>
            </li>
          );
        })}
      </ul>

      <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
        {t('result.packaging.disclaimer')}
        {analysis.modelAccuracy !== null && analysis.testSetSize !== null && (
          <>
            {' '}
            {/* Quoting our own measured accuracy inline is disproportionately
                credible — it shows the number is real and that we know its limits. */}
            {t('result.packaging.accuracy', {
              accuracy: formatPercent(analysis.modelAccuracy),
              n: analysis.testSetSize,
            })}
          </>
        )}
      </p>
    </Card>
  );
}
