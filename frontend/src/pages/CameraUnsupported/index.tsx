// P22 — Camera unsupported  ·  /camera-unsupported
//
// This is the most load-bearing of the utility pages. getUserMedia fails
// silently on plain HTTP, and camera failure sits in the risk register as a
// demo-killer (CLAUDE.md §3.7, §7). So this page does three things a generic
// error page would not:
//
//   1. Names the ACTUAL reason, rather than "camera unavailable"
//   2. Gives both working alternatives, because a scan must never dead-end
//   3. Tells a developer how to fix the HTTPS case, since that is the one that
//      will bite during testing on a phone
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { CameraOff, Keyboard, Upload } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { StatusPage } from '../../components/ui/StatusPage';

type Reason = 'insecure' | 'unsupported' | 'denied';

/**
 * Distinguishes the three failure modes, because the fix differs completely.
 * An insecure context is a deployment problem; a missing API is the browser; a
 * refusal is the user or the device.
 */
function detectReason(): Reason {
  if (typeof window === 'undefined') return 'denied';
  if (!window.isSecureContext) return 'insecure';
  if (!navigator.mediaDevices?.getUserMedia) return 'unsupported';
  return 'denied';
}

export default function CameraUnsupported() {
  const { t } = useTranslation();
  const reason = detectReason();

  const reasonKey =
    reason === 'insecure'
      ? 'cameraUnsupported.reasonInsecure'
      : reason === 'unsupported'
        ? 'cameraUnsupported.reasonUnsupported'
        : 'cameraUnsupported.reasonDenied';

  return (
    <StatusPage
      icon={CameraOff}
      tone="warning"
      title={t('cameraUnsupported.title')}
      body={t(reasonKey)}
    >
      <h2 className="mt-8 text-sm font-semibold text-brand-900">
        {t('cameraUnsupported.stillWorks')}
      </h2>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Card className="flex h-full flex-col">
          <Upload aria-hidden className="size-5 text-brand-900" />
          <h3 className="mt-3 font-medium text-brand-900">{t('cameraUnsupported.uploadTitle')}</h3>
          <p className="mt-1 flex-1 text-sm text-slate-600">{t('cameraUnsupported.uploadBody')}</p>
          <Link to="/scan" className="mt-4">
            <Button variant="secondary" className="w-full">
              {t('cameraUnsupported.uploadCta')}
            </Button>
          </Link>
        </Card>

        {/* The fastest route, and the one that needs nothing at all. */}
        <Card className="flex h-full flex-col">
          <Keyboard aria-hidden className="size-5 text-brand-900" />
          <h3 className="mt-3 font-medium text-brand-900">{t('cameraUnsupported.manualTitle')}</h3>
          <p className="mt-1 flex-1 text-sm text-slate-600">{t('cameraUnsupported.manualBody')}</p>
          <Link to="/scan" className="mt-4">
            <Button className="w-full">{t('cameraUnsupported.manualCta')}</Button>
          </Link>
        </Card>
      </div>

      {/* Only shown for the insecure-context case, where it is actionable. */}
      {reason === 'insecure' && (
        <Card className="mt-4 border-slate-200 bg-slate-50">
          <h3 className="text-sm font-semibold text-brand-900">
            {t('cameraUnsupported.fixTitle')}
          </h3>
          <p className="mt-1 text-sm text-slate-600">{t('cameraUnsupported.fixBody')}</p>
        </Card>
      )}
    </StatusPage>
  );
}
