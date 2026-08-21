// P1 — Landing / Home  ·  /
// Explains the product in ten seconds and routes the user into a scan.
// Guest scanning is allowed: the core flow is never gated behind signup.
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Camera, FileSearch, Keyboard, Search, Store, User } from 'lucide-react';
import * as registryApi from '../../api/registry';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, CardHeader, CardTitle } from '../../components/ui/Card';

function formatCount(value: number): string {
  return new Intl.NumberFormat('en-IN').format(value);
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium' }).format(date);
}

/**
 * Live registry counters. These are the credibility centrepiece of the page:
 * "we checked 14,320 records" reads as a completed search, where a generic
 * feature card reads as marketing.
 */
function StatsStrip() {
  const { t } = useTranslation();
  const { data, isPending, isError } = useQuery({
    queryKey: ['registry', 'stats'],
    queryFn: () => registryApi.stats(),
  });

  const entries = [
    { value: data?.batchRecords, label: t('landing.stats.batchRecords') },
    { value: data?.alerts, label: t('landing.stats.alerts') },
    { value: data?.scansPerformed, label: t('landing.stats.scans') },
  ];

  return (
    <section aria-labelledby="stats-title" className="border-y border-slate-200 bg-white">
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <h2 id="stats-title" className="text-sm font-semibold text-slate-500">
          {t('landing.stats.title')}
        </h2>

        <dl className="mt-4 grid gap-6 sm:grid-cols-3">
          {entries.map((entry) => (
            <div key={entry.label}>
              <dd className="text-3xl font-semibold tabular-nums tracking-tight text-brand-900">
                {isPending ? (
                  <span className="inline-block h-9 w-24 animate-pulse rounded bg-slate-200" />
                ) : isError || entry.value === undefined ? (
                  '—'
                ) : (
                  formatCount(entry.value)
                )}
              </dd>
              <dt className="mt-1 text-sm text-slate-600">{entry.label}</dt>
            </div>
          ))}
        </dl>

        {data && (
          <p className="mt-4 text-xs text-slate-500">
            {t('landing.stats.updated', { date: formatDate(data.registryUpdatedAt) })}
          </p>
        )}
        {isError && <p className="mt-4 text-xs text-slate-500">{t('common.unreachable')}</p>}
      </div>
    </section>
  );
}

/** Recent public alerts feed — proves the registry is live, not a static demo. */
function RecentAlerts() {
  const { t } = useTranslation();
  const { data, isPending, isError } = useQuery({
    queryKey: ['registry', 'recent'],
    queryFn: () => registryApi.recentAlerts(5),
  });

  return (
    <Card flush>
      <CardHeader>
        <CardTitle>{t('landing.recent.title')}</CardTitle>
        <Link
          to="/registry"
          className="text-sm text-info underline underline-offset-2 hover:no-underline"
        >
          {t('common.viewAll')}
        </Link>
      </CardHeader>

      {isPending && (
        <ul className="divide-y divide-slate-100">
          {[0, 1, 2].map((row) => (
            <li key={row} className="p-5">
              <span className="block h-4 w-2/3 animate-pulse rounded bg-slate-200" />
              <span className="mt-2 block h-3 w-1/2 animate-pulse rounded bg-slate-100" />
            </li>
          ))}
        </ul>
      )}

      {isError && <p className="p-5 text-sm text-slate-600">{t('common.unreachable')}</p>}

      {data && data.length === 0 && (
        <p className="p-5 text-sm text-slate-600">{t('landing.recent.empty')}</p>
      )}

      {data && data.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {data.map((record) => (
            <li key={record.id}>
              <Link
                to={`/batch/${record.id}`}
                className="flex items-start justify-between gap-4 p-5 transition hover:bg-slate-50"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-brand-900">{record.drugName}</span>
                    {/* CDSCO's own terminology, not a paraphrase (I7). */}
                    <Badge tone="recalled">Not of Standard Quality</Badge>
                  </div>
                  <p className="mt-1 truncate text-sm text-slate-600">
                    {t('landing.recent.batch')} {record.batchNumber} ·{' '}
                    {t('landing.recent.manufacturer')} {record.manufacturer}
                  </p>
                </div>
                <span className="shrink-0 text-sm text-slate-500">
                  {formatDate(record.alertPublishedAt)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function Landing() {
  const { t } = useTranslation();

  const steps = [
    { icon: Camera, titleKey: 'landing.how.step1Title', bodyKey: 'landing.how.step1Body' },
    { icon: FileSearch, titleKey: 'landing.how.step2Title', bodyKey: 'landing.how.step2Body' },
    { icon: ArrowRight, titleKey: 'landing.how.step3Title', bodyKey: 'landing.how.step3Body' },
  ];

  return (
    <>
      {/* Hero */}
      <section className="bg-brand-900">
        <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20">
          {/* Identity first: the name, then plainly what it does. A visitor should
              know both within a couple of seconds. */}
          <h1 className="max-w-3xl">
            <span className="block text-4xl font-semibold tracking-tight text-white sm:text-5xl">
              {t('app.name')}
            </span>
            <span className="mt-3 block text-lg font-normal text-brand-100 sm:text-xl">
              {t('landing.what')}
            </span>
          </h1>

          <p className="mt-6 max-w-2xl text-base text-brand-100">{t('landing.subhead')}</p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link to="/scan">
              <Button size="lg" variant="secondary">
                <Camera aria-hidden className="size-5" />
                {t('landing.ctaScan')}
              </Button>
            </Link>
            <Link to="/registry">
              <Button
                size="lg"
                variant="ghost"
                className="text-white hover:bg-white/10 focus-visible:outline-white"
              >
                <Search aria-hidden className="size-5" />
                {t('landing.ctaRegistry')}
              </Button>
            </Link>
          </div>

          <p className="mt-4 text-sm text-brand-100">{t('landing.guestNote')}</p>
        </div>
      </section>

      <StatsStrip />

      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        {/* How it works */}
        <section aria-labelledby="how-title">
          <h2 id="how-title" className="text-lg font-semibold text-brand-900">
            {t('landing.how.title')}
          </h2>
          <ol className="mt-5 grid gap-4 md:grid-cols-3">
            {steps.map((step, index) => {
              const Icon = step.icon;
              return (
                <li key={step.titleKey}>
                  <Card className="h-full">
                    <div className="flex items-center gap-3">
                      <span className="flex size-9 items-center justify-center rounded-lg bg-brand-50 text-brand-900">
                        <Icon aria-hidden className="size-5" />
                      </span>
                      <span className="text-xs font-medium uppercase tracking-wide text-slate-500">
                        Step {index + 1}
                      </span>
                    </div>
                    <h3 className="mt-3 font-medium text-brand-900">{t(step.titleKey)}</h3>
                    <p className="mt-1 text-sm text-slate-600">{t(step.bodyKey)}</p>
                  </Card>
                </li>
              );
            })}
          </ol>
        </section>

        {/* Role split */}
        <section aria-labelledby="roles-title" className="mt-12">
          <h2 id="roles-title" className="text-lg font-semibold text-brand-900">
            {t('landing.roles.title')}
          </h2>
          <div className="mt-5 grid gap-4 md:grid-cols-2">
            <Card className="flex h-full flex-col">
              <User aria-hidden className="size-6 text-brand-900" />
              <h3 className="mt-3 font-medium text-brand-900">{t('landing.roles.patientTitle')}</h3>
              <p className="mt-1 flex-1 text-sm text-slate-600">{t('landing.roles.patientBody')}</p>
              <Link to="/scan" className="mt-4">
                <Button variant="secondary" className="w-full sm:w-auto">
                  {t('landing.roles.patientCta')}
                </Button>
              </Link>
            </Card>

            <Card className="flex h-full flex-col">
              <Store aria-hidden className="size-6 text-brand-900" />
              <h3 className="mt-3 font-medium text-brand-900">
                {t('landing.roles.pharmacistTitle')}
              </h3>
              <p className="mt-1 flex-1 text-sm text-slate-600">
                {t('landing.roles.pharmacistBody')}
              </p>
              <Link to="/register" className="mt-4">
                <Button variant="secondary" className="w-full sm:w-auto">
                  {t('landing.roles.pharmacistCta')}
                </Button>
              </Link>
            </Card>
          </div>
        </section>

        {/* Recent alerts + limits */}
        <div className="mt-12 grid gap-4 lg:grid-cols-5">
          <div className="lg:col-span-3">
            <RecentAlerts />
          </div>

          {/* Stated up front, not buried. Amber, never green (I2). */}
          <aside className="lg:col-span-2">
            <Card className="h-full border-verdict-no-alert-border bg-verdict-no-alert-bg">
              <div className="flex items-center gap-2">
                <Keyboard aria-hidden className="size-5 text-verdict-no-alert" />
                <h2 className="font-semibold text-brand-900">{t('landing.limits.title')}</h2>
              </div>
              <p className="mt-3 text-sm text-slate-700">{t('landing.limits.body')}</p>
              <p className="mt-3 text-sm font-medium text-slate-800">
                {t('landing.limits.advice')}
              </p>
            </Card>
          </aside>
        </div>
      </div>
    </>
  );
}
