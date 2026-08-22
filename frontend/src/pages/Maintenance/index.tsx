// P22 — Maintenance  ·  /maintenance
//
// Points at CDSCO directly. If we are down, the underlying alerts still exist —
// saying so is more useful than an apology, and it reinforces that we are a
// delivery layer over a public source rather than the source itself.
import { useTranslation } from 'react-i18next';
import { ExternalLink, Wrench } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { StatusPage } from '../../components/ui/StatusPage';

export default function Maintenance() {
  const { t } = useTranslation();

  return (
    <StatusPage
      icon={Wrench}
      tone="warning"
      title={t('maintenance.title')}
      body={t('maintenance.body')}
      actions={
        <Button
          onClick={() => {
            window.location.reload();
          }}
        >
          {t('maintenance.retry')}
        </Button>
      }
    >
      <div className="mt-4 px-1">
        <p className="text-xs text-slate-500">{t('maintenance.note')}</p>
        <a
          href="https://cdsco.gov.in"
          target="_blank"
          rel="noreferrer noopener"
          className="mt-2 inline-flex items-center gap-1.5 text-sm text-info underline underline-offset-2 hover:no-underline"
        >
          <ExternalLink aria-hidden className="size-4" />
          {t('maintenance.cdsco')}
        </a>
      </div>
    </StatusPage>
  );
}
