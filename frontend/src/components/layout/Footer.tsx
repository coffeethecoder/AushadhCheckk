import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

/**
 * CDSCO attribution and the standing disclaimer (P1, Invariant I6).
 * This footer is required on every page — the disclaimer is not optional copy.
 */
export function Footer() {
  const { t } = useTranslation();

  return (
    <footer className="mt-auto border-t border-slate-200 bg-white">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 sm:px-6 md:grid-cols-3">
        <div className="md:col-span-2">
          <h2 className="text-sm font-semibold text-brand-900">{t('footer.sourceTitle')}</h2>
          <p className="mt-2 max-w-prose text-sm text-slate-600">{t('footer.sourceBody')}</p>
          <p className="mt-3 max-w-prose text-xs text-slate-500">{t('footer.disclaimer')}</p>
        </div>
        <div className="flex flex-col gap-2 text-sm md:items-end">
          <a
            href="https://cdsco.gov.in"
            target="_blank"
            rel="noreferrer noopener"
            className="text-info underline underline-offset-2 hover:no-underline"
          >
            {t('footer.cdsco')}
          </a>
          <Link to="/about" className="text-info underline underline-offset-2 hover:no-underline">
            {t('footer.methodology')}
          </Link>
          {/* Global fallback: on every page, so nobody is ever stuck with
              nowhere to report a bad record. */}
          <Link
            to="/report?kind=app_problem"
            className="text-info underline underline-offset-2 hover:no-underline"
          >
            {t('report.entry.footer')}
          </Link>
          <span className="text-xs text-slate-500">{t('footer.team')}</span>
        </div>
      </div>
    </footer>
  );
}
