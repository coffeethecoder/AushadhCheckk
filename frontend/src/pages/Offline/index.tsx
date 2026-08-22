// P22 — Offline  ·  /offline
//
// Reacts to the connection coming back rather than making the user guess. The
// manual-entry note is honest: §7 specifies that typing a batch number works
// offline against a cached registry, but that cache is not built yet, so we say
// so rather than sending someone to a tab that will fail.
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { WifiOff } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { StatusPage } from '../../components/ui/StatusPage';
import { useOffline } from '../../contexts/OfflineContext';

export default function Offline() {
  const { t } = useTranslation();
  const { isOnline } = useOffline();

  return (
    <StatusPage
      icon={WifiOff}
      tone="warning"
      title={isOnline ? t('offline.restored') : t('offline.title')}
      body={isOnline ? t('offline.restoredBody') : t('offline.body')}
      actions={
        isOnline ? (
          <Link to="/scan">
            <Button>{t('offline.continue')}</Button>
          </Link>
        ) : (
          <Button
            onClick={() => {
              window.location.reload();
            }}
          >
            {t('offline.retry')}
          </Button>
        )
      }
    >
      {!isOnline && <p className="mt-4 px-1 text-xs text-slate-500">{t('offline.manualNote')}</p>}
    </StatusPage>
  );
}
