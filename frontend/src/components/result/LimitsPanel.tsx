import { useTranslation } from 'react-i18next';
import { Card, CardTitle } from '../ui/Card';

/**
 * Zone 6. Judges and pharmacists both respond well to this — naming our own
 * limits is what makes the rest of the page credible.
 *
 * Closes with direction to a pharmacist or doctor (Invariant I6). Do not remove
 * that line, and do not replace it with advice about the medicine itself.
 */
export function LimitsPanel() {
  const { t } = useTranslation();

  const items = [
    t('result.limits.item1'),
    t('result.limits.item2'),
    t('result.limits.item3'),
    t('result.limits.item4'),
  ];

  return (
    <Card>
      <CardTitle>{t('result.limits.title')}</CardTitle>
      <p className="mt-2 text-sm text-slate-700">{t('result.limits.intro')}</p>
      <ul className="mt-3 space-y-1.5">
        {items.map((item) => (
          <li key={item} className="flex gap-2 text-sm text-slate-700">
            <span aria-hidden className="text-slate-400">
              ·
            </span>
            <span>{item}</span>
          </li>
        ))}
      </ul>
      <p className="mt-4 border-t border-slate-100 pt-3 text-sm font-medium text-slate-800">
        {t('result.limits.advice')}
      </p>
    </Card>
  );
}
