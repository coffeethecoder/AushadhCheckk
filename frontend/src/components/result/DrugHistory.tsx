import { useTranslation } from 'react-i18next';
import { Card, CardTitle } from '../ui/Card';
import { formatDate } from '../../lib/format';
import type { DrugProfile } from '../../api/types';

/**
 * Zone 3. Surfaces recurring quality patterns per molecule — invisible in the
 * current system. Counts only; no score (Invariant I2a).
 */
export function DrugHistory({ profile }: { profile: DrugProfile | null }) {
  const { t } = useTranslation();

  if (!profile) {
    return (
      <Card>
        <CardTitle>{t('result.drug.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-600">{t('result.drug.unavailable')}</p>
      </Card>
    );
  }

  const topCount = profile.mostCommonReason
    ? profile.reasonDistribution[profile.mostCommonReason]
    : undefined;

  return (
    <Card>
      <CardTitle>{t('result.drug.title')}</CardTitle>

      <p className="mt-3 text-base font-semibold uppercase tracking-wide text-brand-900">
        {profile.canonicalName}
      </p>

      <p className="mt-1 text-sm text-slate-700">
        {profile.alertCount > 0
          ? t('result.drug.summary', {
              count: profile.alertCount,
              manufacturers: profile.manufacturerCount,
              since: formatDate(profile.since),
            })
          : t('result.drug.none')}
      </p>

      {profile.mostCommonReason && topCount !== undefined && (
        <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
          {t('result.drug.mostCommon', {
            reason: profile.mostCommonReason,
            count: topCount,
            total: profile.alertCount,
          })}
        </p>
      )}
    </Card>
  );
}
