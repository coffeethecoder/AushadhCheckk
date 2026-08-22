// P22 — 500  ·  /error
//
// Generic by design. A user-facing error page never carries a stack trace, an
// exception message, or a version number (CLAUDE.md §3.11) — those go to logs.
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ServerCrash } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { StatusPage } from '../../components/ui/StatusPage';

export default function ServerError() {
  const { t } = useTranslation();

  return (
    <StatusPage
      icon={ServerCrash}
      tone="error"
      code={t('serverError.code')}
      title={t('serverError.title')}
      body={t('serverError.body')}
      actions={
        <>
          <Button
            onClick={() => {
              window.location.reload();
            }}
          >
            {t('serverError.retry')}
          </Button>
          <Link to="/">
            <Button variant="secondary">{t('serverError.home')}</Button>
          </Link>
          <Link to="/report?kind=app_problem">
            <Button variant="ghost">{t('serverError.report')}</Button>
          </Link>
        </>
      }
    />
  );
}
