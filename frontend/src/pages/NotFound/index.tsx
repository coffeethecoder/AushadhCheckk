// P22 — 404  ·  catch-all route
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { FileQuestion } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { StatusPage } from '../../components/ui/StatusPage';

export default function NotFound() {
  const { t } = useTranslation();

  return (
    <StatusPage
      icon={FileQuestion}
      code={t('notFound.code')}
      title={t('notFound.title')}
      body={t('notFound.body')}
      actions={
        <>
          <Link to="/">
            <Button>{t('notFound.home')}</Button>
          </Link>
          <Link to="/scan">
            <Button variant="secondary">{t('notFound.scan')}</Button>
          </Link>
          <Link to="/registry">
            <Button variant="ghost">{t('notFound.registry')}</Button>
          </Link>
        </>
      }
    />
  );
}
