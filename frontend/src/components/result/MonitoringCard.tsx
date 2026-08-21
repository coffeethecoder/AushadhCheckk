import { BellRing } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { formatCount } from '../../lib/format';

/**
 * Zone 5 — the backward-channel on-ramp, and the most important CTA in the
 * product. It turns a null result into an ongoing service, and it is the moment
 * the differentiator becomes visible to the user.
 *
 * For a signed-in user enrollment is automatic and this card confirms it.
 * For a guest it is the highest-value conversion moment in the app.
 */
export function MonitoringCard({
  batchNumber,
  enrolled,
  monitoredBatchCount,
  onEnroll,
  isEnrolling = false,
}: {
  batchNumber: string;
  enrolled: boolean;
  monitoredBatchCount: number;
  onEnroll?: () => void;
  isEnrolling?: boolean;
}) {
  const { t } = useTranslation();

  return (
    <Card className="border-brand-100 bg-brand-50">
      <div className="flex items-start gap-3">
        <BellRing aria-hidden className="mt-0.5 size-5 shrink-0 text-brand-900" />
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold text-brand-900">{t('result.monitoring.title')}</h2>

          <p className="mt-2 text-sm text-slate-700">
            {enrolled
              ? t('result.monitoring.enrolled')
              : t('result.monitoring.body', { batch: batchNumber })}
          </p>

          {!enrolled && onEnroll && (
            <Button className="mt-4" onClick={onEnroll} disabled={isEnrolling}>
              {t('result.monitoring.cta')}
            </Button>
          )}

          <p className="mt-3 text-xs text-slate-600">
            {t('result.monitoring.count', { count: formatCount(monitoredBatchCount) })}
          </p>
        </div>
      </div>
    </Card>
  );
}
