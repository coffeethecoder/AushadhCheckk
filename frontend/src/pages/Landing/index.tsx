// P1 — Landing / Home · /
//
// AushadhCheck landing page.
// Guest scanning is allowed: the core flow is never gated behind signup.

import { Suspense, lazy, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';

import {
  AlertCircle,
  Camera,
  FileText,
  Info,
  Layers,
  Search,
  Store,
  TrendingUp,
  User,
} from 'lucide-react';

import LandingHeroImg from '../../assets/landingpage.png';
import { GlobalSpotlight, ParticleCard } from '../../components/ui/MagicBento';

import * as registryApi from '../../api/registry';

import { Button } from '../../components/ui/Button';

import { Card, CardHeader, CardTitle } from '../../components/ui/Card';

/* =========================================================
   HELPERS
========================================================= */

function formatCount(value: number): string {
  return new Intl.NumberFormat('en-IN').format(value);
}

/**
 * The company name without its postal address.
 *
 * CDSCO publishes manufacturer as one free-text field with the full factory
 * address appended — "Macleods Pharmaceuticals Ltd. - Khasra No. 21,22,66,67 &
 * 68, Aho-Yangtam, ... Sikkim - 737135". Rendered whole it truncates mid-address
 * and every row looks the same, so the one part that identifies the company is
 * the part that gets cut off.
 *
 * Display only. The stored value is untouched and the batch page still shows it
 * in full (Invariant I7) — nothing here decides anything.
 */
const LEGAL_SUFFIX =
  /^(.*?\b(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Ltd\.?|Limited|LLP|Inc\.?|Co\.?))(?=[\s,.-]|$)/i;

function manufacturerName(full: string): string {
  const trimmed = full.trim();

  const withSuffix = LEGAL_SUFFIX.exec(trimmed);
  if (withSuffix?.[1] && withSuffix[1].length >= 3) {
    return withSuffix[1].trim();
  }

  // No legal suffix to anchor on — fall back to the first comma, which is where
  // the address usually starts.
  const beforeComma = trimmed.split(',')[0]?.trim();
  return beforeComma && beforeComma.length >= 3 ? beforeComma : trimmed;
}

function formatDate(iso: string): string {
  const date = new Date(iso);

  if (Number.isNaN(date.getTime())) {
    return '—';
  }

  return new Intl.DateTimeFormat('en-IN', {
    dateStyle: 'medium',
  }).format(date);
}

/* =========================================================
   STAT CARD
========================================================= */

interface StatCardProps {
  icon: React.ElementType;
  value: React.ReactNode;
  label: string;
  description?: string;
}

function StatCard({ icon: Icon, value, label, description }: StatCardProps) {
  return (
    <ParticleCard
      className="magic-bento-card magic-bento-card--border-glow group relative border-slate-200 bg-white p-5 hover:-translate-y-0.5 hover:shadow-md hover:bg-gradient-to-br hover:from-white hover:to-brand-50/50"
      enableTilt={true}
      enableMagnetism={false}
      clickEffect={true}
      particleCount={8}
    >
      <div className="flex items-start justify-between gap-4 relative z-10">
        <div className="min-w-0">
          <dd className="text-3xl lg:text-4xl font-bold tracking-tight text-brand-900">{value}</dd>
          <dt className="mt-2 truncate text-sm font-medium text-slate-700">{label}</dt>
          {description && <p className="mt-1 text-xs text-slate-500">{description}</p>}
        </div>
        <div className="flex shrink-0 items-center justify-center rounded-full bg-brand-50 p-3 text-brand-700 transition-colors group-hover:bg-brand-100">
          <Icon className="h-6 w-6" aria-hidden="true" />
        </div>
      </div>
    </ParticleCard>
  );
}

/* =========================================================
   STATS STRIP
========================================================= */

function StatsStrip() {
  const { t } = useTranslation();
  const bentoGridRef = useRef<HTMLDivElement>(null);

  const { data, isPending, isError } = useQuery({
    queryKey: ['registry', 'stats'],
    queryFn: () => registryApi.stats(),
  });

  return (
    <section aria-labelledby="stats-title" className="border-y border-slate-200 bg-slate-50/50">
      <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        {/* Section heading */}
        <div className="mb-7">
          <p className="text-sm font-semibold uppercase tracking-[0.16em] text-brand-700">
            AushadhCheck
          </p>

          <h2
            id="stats-title"
            className="mt-2 text-3xl sm:text-4xl font-bold tracking-tight text-brand-900"
          >
            Registry at a glance
          </h2>

          <p className="mt-3 max-w-2xl text-base sm:text-lg text-slate-600">
            Live regulatory data, verification performance and platform capabilities in one place.
          </p>
        </div>

        {/* =================================================
            SIX STAT CARDS
        ================================================= */}

        <div className="bento-section" ref={bentoGridRef}>
          <GlobalSpotlight gridRef={bentoGridRef} glowColor="16, 185, 129" />
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {/* 1 — LIVE REGISTRY */}
            <div className="h-full animate-fade-in-up stagger-1">
              <StatCard
                icon={Layers}
                value={
                  isPending ? (
                    <span className="inline-block h-8 w-20 animate-pulse rounded bg-slate-200" />
                  ) : isError || data?.batchRecords === undefined ? (
                    '—'
                  ) : (
                    formatCount(data.batchRecords)
                  )
                }
                label="Live Registry Records"
                description="Current batch records"
              />
            </div>

            {/* 2 — LIVE RECALL ALERTS */}
            <div className="h-full animate-fade-in-up stagger-2">
              <StatCard
                icon={AlertCircle}
                value={
                  isPending ? (
                    <span className="inline-block h-8 w-20 animate-pulse rounded bg-slate-200" />
                  ) : isError || data?.alerts === undefined ? (
                    '—'
                  ) : (
                    formatCount(data.alerts)
                  )
                }
                label="Recall Alerts"
                description="Published NSQ alerts"
              />
            </div>

            {/* 3 — SCANS */}
            <div className="h-full animate-fade-in-up stagger-3">
              <StatCard
                icon={Camera}
                value={
                  isPending ? (
                    <span className="inline-block h-8 w-20 animate-pulse rounded bg-slate-200" />
                  ) : isError || data?.scansPerformed === undefined ? (
                    '—'
                  ) : (
                    formatCount(data.scansPerformed)
                  )
                }
                label="Scans Performed"
                description="Medicine verification scans"
              />
            </div>

            {/* 4 — OCR ACCURACY */}
            <div className="h-full animate-fade-in-up stagger-4">
              <StatCard
                icon={TrendingUp}
                value="78%"
                label="OCR Model Accuracy"
                description="Current recognition accuracy"
              />
            </div>

            {/* 5 — DATA COVERAGE */}
            <div className="h-full animate-fade-in-up stagger-5">
              <StatCard
                icon={FileText}
                value="2019–Present"
                label="Recall Data Coverage"
                description="Historical CDSCO recall data"
              />
            </div>

            {/* 6 — VERIFICATION SPEED */}
            <div className="h-full animate-fade-in-up stagger-6">
              <StatCard
                icon={Search}
                value="< 2 sec"
                label="Batch Verification"
                description="Typical verification response"
              />
            </div>
          </dl>
        </div>

        {/* Last updated */}
        {data && (
          <p className="mt-5 text-xs text-slate-500">
            {t('landing.stats.updated', {
              date: formatDate(data.registryUpdatedAt),
            })}
          </p>
        )}

        {isError && <p className="mt-3 text-xs text-slate-500">{t('common.unreachable')}</p>}
      </div>
    </section>
  );
}

const RecallAnalytics = lazy(() => import('./RecallAnalytics'));

/** Same card as RecallAnalytics' own loading state, so nothing jumps when it swaps. */
function RecallAnalyticsFallback() {
  return (
    <section className="mt-14">
      <Card className="p-8">
        <div className="flex items-center gap-3">
          <div className="size-5 animate-spin rounded-full border-2 border-slate-200 border-t-brand-900" />
          <div>
            <h2 className="font-semibold text-brand-900">Loading recall analytics...</h2>
            <p className="mt-1 text-sm text-slate-500">Fetching live CDSCO recall statistics.</p>
          </div>
        </div>
      </Card>
    </section>
  );
}

/* =========================================================
   RECENT ALERTS
========================================================= */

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

      {/* LOADING */}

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

      {/* ERROR */}

      {isError && <p className="p-5 text-sm text-slate-600">{t('common.unreachable')}</p>}

      {/* EMPTY */}

      {data && data.length === 0 && (
        <p className="p-5 text-sm text-slate-600">{t('landing.recent.empty')}</p>
      )}

      {/* DATA */}

      {data && data.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {data.map((record) => (
            <li key={record.id}>
              <Link to={`/batch/${record.id}`} className="block p-5 transition hover:bg-slate-50">
                <div className="flex items-start justify-between gap-4">
                  <span className="min-w-0 font-medium text-brand-900">{record.drugName}</span>

                  <time
                    dateTime={record.alertPublishedAt}
                    className="shrink-0 text-sm tabular-nums text-slate-500"
                  >
                    {formatDate(record.alertPublishedAt)}
                  </time>
                </div>

                <p className="mt-1 truncate text-sm text-slate-600">
                  <span className="font-mono">{record.batchNumber}</span>
                  {' · '}
                  {/* Company name only. `title` keeps the registered address
                      reachable without spending a whole row on it. */}
                  <span title={record.manufacturer}>{manufacturerName(record.manufacturer)}</span>
                </p>

                {/* The reason this batch failed. Previously every row carried an
                    identical "Not of Standard Quality" badge — true of all 6,383
                    records, so it distinguished nothing while being the loudest
                    thing on the row. The reason differs per alert and is the
                    part a pharmacist actually reads. */}
                <p className="mt-2.5 border-l-2 border-verdict-recalled-border pl-3 text-sm leading-snug text-slate-700">
                  {record.nsqReason}
                </p>

                {record.testingLab && (
                  <p className="mt-1.5 pl-3 text-xs text-slate-500">
                    {t('landing.recent.testedAt')} {record.testingLab}
                  </p>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/* =========================================================
   LANDING PAGE
========================================================= */

export default function Landing() {
  const { t } = useTranslation();

  // Same query the stats strip uses, so it is served from cache rather than
  // refetched. The eyebrow states a live, checkable figure instead of a claim.
  const { data: registry } = useQuery({
    queryKey: ['registry', 'stats'],
    queryFn: () => registryApi.stats(),
  });

  return (
    <>
      {/* =================================================
          HERO
      ================================================= */}

      <section className="relative isolate overflow-hidden bg-brand-950">
        {/* Depth, in three cheap layers. The previous hero asked for a radial
            gradient from `brand-700`, which was never defined as a token, so it
            rendered as one flat fill. */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(75%_60%_at_50%_0%,var(--color-brand-700)_0%,var(--color-brand-900)_45%,var(--color-brand-950)_100%)]"
        />
        {/* Faint grid, to stop a large dark area reading as empty. Masked so it
            fades out before it reaches the copy. */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 -z-10 opacity-[0.07] [background-image:linear-gradient(to_right,white_1px,transparent_1px),linear-gradient(to_bottom,white_1px,transparent_1px)] [background-size:56px_56px] [mask-image:radial-gradient(70%_60%_at_50%_0%,black,transparent)]"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -top-24 left-1/2 -z-10 size-[38rem] -translate-x-1/2 rounded-full bg-brand-500/10 blur-[120px]"
        />

        <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20 lg:py-24">
          <div className="grid items-center gap-12 lg:grid-cols-[1.05fr_0.95fr] lg:gap-10">
            {/* TEXT COLUMN */}
            <div className="max-w-2xl">
              {/* Eyebrow. Carries a real, checkable number rather than a slogan —
                  the point of the product is that this data is verifiable. */}
              <div className="animate-fade-in-up stagger-1 inline-flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-full border border-white/15 bg-white/5 px-3.5 py-1.5 backdrop-blur-sm">
                <span className="text-xs font-medium tracking-wide text-brand-100">
                  {t('landing.eyebrow')}
                </span>
                {registry?.alerts !== undefined && (
                  <>
                    {/* Hidden once the badge wraps, otherwise the separator is
                        left stranded at the end of the first line. */}
                    <span
                      aria-hidden
                      className="hidden size-1 rounded-full bg-brand-400/70 sm:block"
                    />
                    <span className="font-mono text-xs tabular-nums text-brand-200">
                      {t('landing.heroAlerts', { count: formatCount(registry.alerts) })}
                    </span>
                  </>
                )}
              </div>

              <h1 className="mt-6">
                <span className="animate-fade-in-up stagger-1 block text-[2.75rem] font-semibold leading-[1.05] tracking-tight text-white sm:text-6xl lg:text-[4.25rem]">
                  {t('app.name')}
                </span>
                <span className="animate-fade-in-up stagger-2 mt-5 block max-w-xl text-xl font-normal leading-snug text-brand-100 sm:text-2xl">
                  {t('landing.what')}
                </span>
              </h1>

              <div className="animate-fade-in-up stagger-4 mt-9 flex flex-wrap items-center gap-3">
                <Link to="/scan">
                  <Button
                    size="lg"
                    variant="secondary"
                    className="group border-0 shadow-lg shadow-brand-950/40 transition-transform duration-200 hover:-translate-y-0.5"
                  >
                    <Camera
                      aria-hidden
                      className="size-5 transition-transform duration-200 group-hover:scale-110"
                    />
                    {t('landing.ctaScan')}
                  </Button>
                </Link>

                {/* Outlined, not ghost. As a ghost this sat on a dark fill with
                    no border and read as inert text rather than a control. */}
                <Link to="/registry">
                  <Button
                    size="lg"
                    variant="ghost"
                    className="border border-white/25 text-white backdrop-blur-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-white/40 hover:bg-white/10 focus-visible:outline-white"
                  >
                    <Search aria-hidden className="size-5" />
                    {t('landing.ctaRegistry')}
                  </Button>
                </Link>
              </div>

              <p className="animate-fade-in-up stagger-5 mt-6 flex items-center gap-2 text-sm text-brand-200/75">
                <span aria-hidden className="size-1.5 rounded-full bg-brand-400/80" />
                {t('landing.guestNote')}
              </p>
            </div>

            {/* VISUAL COLUMN */}
            <div className="animate-fade-in-up stagger-3 relative mx-auto hidden w-full max-w-lg lg:block">
              <div
                aria-hidden
                className="pointer-events-none absolute left-1/2 top-1/2 size-3/4 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand-500/20 blur-[100px]"
              />
              <div className="relative flex aspect-4/3 w-full items-center justify-center p-6">
                <img
                  src={LandingHeroImg}
                  alt=""
                  className="size-full object-contain drop-shadow-2xl transition-transform duration-500 hover:scale-[1.03]"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Seam into the stats strip below, instead of a hard colour edge. */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-linear-to-b from-transparent to-black/15"
        />
      </section>

      {/* =================================================
          SIX STAT CARDS
      ================================================= */}

      <StatsStrip />

      {/* =================================================
          MAIN CONTENT
      ================================================= */}

      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        {/* =================================================
            RECALL ANALYTICS
        ================================================= */}

        <Suspense fallback={<RecallAnalyticsFallback />}>
          <RecallAnalytics />
        </Suspense>

        {/* =================================================
            ROLE SPLIT
        ================================================= */}

        <section aria-labelledby="roles-title" className="mt-12">
          <h2 id="roles-title" className="text-lg font-semibold text-brand-900">
            {t('landing.roles.title')}
          </h2>

          <div className="mt-5 grid gap-4 md:grid-cols-2">
            {/* PATIENT */}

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

            {/* PHARMACIST */}

            <Card className="flex h-full flex-col">
              <Store aria-hidden className="size-6 text-brand-900" />

              <h3 className="mt-3 font-medium text-brand-900">
                {t('landing.roles.pharmacistTitle')}
              </h3>

              <p className="mt-1 flex-1 text-sm text-slate-600">
                {t('landing.roles.pharmacistBody')}
              </p>

              <Link to="/register" state={{ role: 'pharmacist' }} className="mt-4">
                <Button variant="secondary" className="w-full sm:w-auto">
                  {t('landing.roles.pharmacistCta')}
                </Button>
              </Link>
            </Card>
          </div>
        </section>

        {/* =================================================
            RECENT ALERTS + LIMITATIONS
        ================================================= */}

        {/* `items-start`, so the aside sizes to its own content. With the
            default `stretch` plus `h-full` below, a short note was pulled to the
            full height of the alert list and left a screen of empty card. */}
        <div className="mt-12 grid items-start gap-4 lg:grid-cols-5">
          {/* RECENT ALERTS */}

          <div className="lg:col-span-3">
            <RecentAlerts />
          </div>

          {/* LIMITATIONS */}

          <aside className="lg:col-span-2 lg:sticky lg:top-24">
            <Card className="border-slate-200 bg-slate-50">
              <div className="flex items-center gap-2">
                {/* Was a keyboard icon, which had nothing to do with the text. */}
                <Info aria-hidden className="size-5 shrink-0 text-brand-700" />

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
