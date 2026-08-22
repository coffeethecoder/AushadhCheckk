// Patient dashboard — the post-login home at `/`.
//
// NOT in the §8 page list; added because signing in should land somewhere
// useful rather than on the marketing page. The spec has dashboards for
// pharmacists (P12) and admins (P16) but none for patients.
//
// Invariant I2, and the way it is most easily broken: there is deliberately NO
// "safe" tile and nothing green. Individually honest `no_alert_on_record`
// results become a false all-clear the moment they are totalled up and coloured,
// so the tiles here count what was checked and what was flagged — never what is
// "fine".
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, BellRing, Camera, ChevronRight, Search } from 'lucide-react';
import * as scanApi from '../../api/scan';
import * as alertsApi from '../../api/alerts';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, CardHeader, CardTitle } from '../../components/ui/Card';
import { useAuth } from '../../contexts/AuthContext';
import { formatCount, formatDate } from '../../lib/format';

function StatTile({ value, label }: { value: number | undefined; label: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-2xl font-semibold tabular-nums tracking-tight text-brand-900">
        {value === undefined ? (
          <span className="inline-block h-8 w-16 animate-pulse rounded bg-slate-200" />
        ) : (
          formatCount(value)
        )}
      </p>
      <p className="mt-1 text-sm text-slate-600">{label}</p>
    </div>
  );
}

export default function Dashboard() {
  const { t } = useTranslation();
  const { user } = useAuth();

  const summary = useQuery({ queryKey: ['scan', 'summary'], queryFn: () => scanApi.summary() });
  const recent = useQuery({
    queryKey: ['scan', 'history', 5],
    queryFn: () => scanApi.history({ limit: 5 }),
  });
  const unread = useQuery({
    queryKey: ['alerts', 'unread-count'],
    queryFn: () => alertsApi.unreadCount(),
  });

  const unreadCount = unread.data?.count ?? 0;

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <div>
        <h1 className="text-xl font-semibold text-brand-900">
          {t('dashboard.greeting', { name: user?.name ?? '' })}
        </h1>
      </div>

      {/* The backward channel, made unmissable. If one of your batches has been
          flagged since you checked it, that is the only thing that matters on
          this screen. */}
      {unreadCount > 0 && (
        <section
          role="status"
          className="flex flex-wrap items-center gap-3 rounded-xl border border-verdict-recalled-border bg-verdict-recalled-bg p-4"
        >
          <AlertTriangle aria-hidden className="size-5 shrink-0 text-verdict-recalled" />
          <p className="flex-1 text-sm font-medium text-slate-900">
            {unreadCount === 1
              ? t('dashboard.alertBannerOne')
              : t('dashboard.alertBannerMany', { count: unreadCount })}
          </p>
          <Link to="/alerts">
            <Button size="sm">{t('dashboard.viewAlerts')}</Button>
          </Link>
        </section>
      )}

      {/* Primary action. A dashboard that buries the scan button has the wrong
          centre of gravity. */}
      <div className="flex flex-wrap gap-3">
        <Link to="/scan">
          <Button size="lg">
            <Camera aria-hidden className="size-5" />
            {t('dashboard.scanCta')}
          </Button>
        </Link>
        <Link to="/registry">
          <Button size="lg" variant="secondary">
            <Search aria-hidden className="size-5" />
            {t('nav.registry')}
          </Button>
        </Link>
      </div>

      <dl className="grid gap-3 sm:grid-cols-3">
        <StatTile value={summary.data?.totalScans} label={t('dashboard.stats.checked')} />
        <StatTile value={summary.data?.withPublishedAlert} label={t('dashboard.stats.withAlert')} />
        <StatTile value={summary.data?.monitoredBatches} label={t('dashboard.stats.monitored')} />
      </dl>

      <Card flush>
        <CardHeader>
          <CardTitle>{t('dashboard.recent.title')}</CardTitle>
          <Link
            to="/history"
            className="text-sm text-info underline underline-offset-2 hover:no-underline"
          >
            {t('dashboard.recent.viewAll')}
          </Link>
        </CardHeader>

        {recent.isPending && (
          <ul className="divide-y divide-slate-100">
            {[0, 1, 2].map((row) => (
              <li key={row} className="p-4">
                <span className="block h-4 w-1/2 animate-pulse rounded bg-slate-200" />
              </li>
            ))}
          </ul>
        )}

        {recent.isError && <p className="p-5 text-sm text-slate-600">{t('common.unreachable')}</p>}

        {recent.data && recent.data.results.length === 0 && (
          <div className="p-5">
            <p className="text-sm text-slate-600">{t('dashboard.recent.empty')}</p>
            <Link to="/scan" className="mt-3 inline-block">
              <Button variant="secondary" size="sm">
                {t('dashboard.recent.emptyCta')}
              </Button>
            </Link>
          </div>
        )}

        {recent.data && recent.data.results.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {recent.data.results.map((scan) => (
              <li key={scan.id}>
                <Link
                  to={`/scan/result/${scan.id}`}
                  className="flex items-center gap-3 p-4 transition hover:bg-slate-50"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-brand-900">
                      {scan.drugName ?? scan.batchNumber}
                    </p>
                    <p className="truncate text-sm text-slate-600">
                      {t('result.common.batch')} {scan.batchNumber} · {formatDate(scan.verifiedAt)}
                    </p>
                  </div>
                  <Badge tone={scan.verdict}>{t(`verdict.${scan.verdict}`)}</Badge>
                  <ChevronRight aria-hidden className="size-4 shrink-0 text-slate-400" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Makes the backward channel legible rather than invisible (P8 note). */}
      <Card className="border-brand-100 bg-brand-50">
        <div className="flex items-start gap-3">
          <BellRing aria-hidden className="mt-0.5 size-5 shrink-0 text-brand-900" />
          <p className="text-sm text-slate-700">{t('dashboard.monitoringNote')}</p>
        </div>
      </Card>
    </div>
  );
}
