import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Card, CardTitle } from '../ui/Card';
import { formatDate, formatMonthYear } from '../../lib/format';
import type { ManufacturerProfile as Profile } from '../../api/types';

/**
 * Zone 2 — the highest-value addition. Computed from our own registry.
 *
 * Invariant I2a: counts and dates only. NEVER a risk score, rating or letter
 * grade — that is an assertion about a named company we cannot defend from
 * incomplete data. Show the facts and let the pharmacist judge.
 */
export function ManufacturerProfile({ profile }: { profile: Profile | null }) {
  const { t } = useTranslation();

  if (!profile) {
    return (
      <Card>
        <CardTitle>{t('result.manufacturer.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-600">{t('result.manufacturer.unavailable')}</p>
      </Card>
    );
  }

  const hasAlerts = profile.alertCount > 0;

  return (
    <Card>
      <CardTitle>{t('result.manufacturer.title')}</CardTitle>

      <p className="mt-3 text-base font-semibold uppercase tracking-wide text-brand-900">
        {profile.canonicalName}
      </p>

      {/* Zero alerts is itself a signal — stated explicitly, never a hidden zone. */}
      <p className="mt-1 text-sm text-slate-700">
        {hasAlerts
          ? profile.alertCount === 1
            ? t('result.manufacturer.summaryOne', { months: profile.periodMonths })
            : t('result.manufacturer.summary', {
                count: profile.alertCount,
                months: profile.periodMonths,
                drugs: profile.drugsAffected,
              })
          : t('result.manufacturer.none')}
      </p>

      {/* Covered period is explicit so the count cannot be read as all-time. */}
      <p className="mt-1 text-xs text-slate-500">
        {t('result.manufacturer.covered', {
          from: formatDate(profile.coveredFrom),
          to: formatDate(profile.coveredTo),
        })}
      </p>

      {hasAlerts && (
        <>
          <ul className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
            {profile.alerts.map((alert) => (
              <li key={alert.batchId} className="py-2.5">
                <Link
                  to={`/batch/${alert.batchId}`}
                  className="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-0.5 rounded text-sm hover:underline sm:grid-cols-[5.5rem_14rem_1fr]"
                >
                  <span className="tabular-nums text-slate-500">{formatMonthYear(alert.date)}</span>
                  <span className="font-medium text-brand-900">{alert.drug}</span>
                  <span className="col-span-2 text-slate-600 sm:col-span-1">{alert.reason}</span>
                </Link>
              </li>
            ))}
          </ul>

          <Link
            to={`/registry?manufacturer=${encodeURIComponent(profile.canonicalName)}`}
            className="mt-4 inline-block text-sm text-info underline underline-offset-2 hover:no-underline"
          >
            {t('result.manufacturer.viewAll')}
          </Link>
        </>
      )}
    </Card>
  );
}
