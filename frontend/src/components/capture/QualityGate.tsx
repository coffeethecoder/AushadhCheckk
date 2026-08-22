import { useTranslation } from 'react-i18next';
import { Check, Loader2 } from 'lucide-react';
import { cn } from '../../lib/cn';
import type { QualityIssue } from '../../lib/blurDetect';

/**
 * The live status pill (P5): "Hold steady", "Too dark", "Glare detected",
 * "Ready".
 *
 * Nothing here is green, including the ready state — a green tick on a scanning
 * screen reads as "this medicine is fine" before we have checked anything
 * (Invariant I2). Ready is white-on-slate: unmistakably positive about the
 * PHOTO, silent about the medicine.
 */
const ISSUE_KEY: Record<NonNullable<QualityIssue>, string> = {
  too_dark: 'scan.quality.tooDark',
  too_bright: 'scan.quality.tooBright',
  glare: 'scan.quality.glare',
  blurry: 'scan.quality.holdSteady',
};

export function QualityGate({ issue, ready }: { issue: QualityIssue; ready: boolean }) {
  const { t } = useTranslation();
  const label = ready ? t('scan.quality.ready') : t(ISSUE_KEY[issue ?? 'blurry']);

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-sm font-medium shadow-sm backdrop-blur',
        ready ? 'bg-white text-brand-900' : 'bg-black/70 text-white',
      )}
    >
      {ready ? (
        <Check aria-hidden className="size-4" />
      ) : (
        <Loader2 aria-hidden className="size-4 animate-spin" />
      )}
      {label}
    </div>
  );
}
