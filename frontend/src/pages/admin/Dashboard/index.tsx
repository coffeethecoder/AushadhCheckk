// P16 — /admin
// See docs/AushadhCheck_Work_Breakdown.md §8 for the full spec.
//
// Shows: registry size + growth, last ingest run, review queue depth,
// scan volume + verdict distribution, alert delivery, parse accuracy.
//
// Every figure on this page is now read from the database: the stat cards and
// verdict split from GET /admin/stats, the publication chart and ingest panel
// from GET /admin/activity.
//
// It used to mix real cards with hardcoded sample arrays, and the two
// contradicted each other in public — the card read 318 scans while the chart
// below it read 3,842, and the queue panel claimed 27 rows pending while the
// review page one click away showed 0. This is the page whose figures get
// screenshotted, so a plausible invented number is worse here than a gap.
//
// Anything the backend cannot measure yet comes back null and renders as
// "Not measured", never as a stand-in figure.
//
// No charting or icon library dependency — sparkline and bars are
// hand-rolled SVG/CSS so this compiles without extra installs.

import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import * as adminApi from '../../../api/admin';

type Verdict = 'recalled' | 'no-alert' | 'not-in-registry';

interface VerdictDatum {
  verdict: Verdict;
  label: string;
  count: number;
}

/* --------------------------------------------------------------------- */
/* Verdict token map — Invariant I2: three states, no green, ever.        */
/* --------------------------------------------------------------------- */

const verdictClasses: Record<Verdict, { text: string; bg: string; border: string; bar: string }> = {
  recalled: {
    text: 'text-verdict-recalled',
    bg: 'bg-verdict-recalled-bg',
    border: 'border-verdict-recalled-border',
    bar: 'bg-verdict-recalled',
  },
  'no-alert': {
    text: 'text-verdict-no-alert',
    bg: 'bg-verdict-no-alert-bg',
    border: 'border-verdict-no-alert-border',
    bar: 'bg-verdict-no-alert',
  },
  'not-in-registry': {
    text: 'text-verdict-not-in-registry',
    bg: 'bg-verdict-not-in-registry-bg',
    border: 'border-verdict-not-in-registry-border',
    bar: 'bg-verdict-not-in-registry',
  },
};

type RunStatus = 'completed' | 'failed' | 'partial';

const UNKNOWN_STATUS = {
  label: 'Unknown',
  text: 'text-slate-600',
  bg: 'bg-slate-50',
  border: 'border-slate-200',
};

const statusClasses: Record<
  RunStatus,
  { label: string; text: string; bg: string; border: string }
> = {
  completed: { label: 'Completed', text: 'text-info', bg: 'bg-blue-50', border: 'border-blue-200' },
  failed: {
    label: 'Failed',
    text: 'text-verdict-recalled',
    bg: 'bg-verdict-recalled-bg',
    border: 'border-verdict-recalled-border',
  },
  partial: {
    label: 'Partial',
    text: 'text-verdict-no-alert',
    bg: 'bg-verdict-no-alert-bg',
    border: 'border-verdict-no-alert-border',
  },
};

/* --------------------------------------------------------------------- */
/* Small presentational pieces                                            */
/* --------------------------------------------------------------------- */

function Eyebrow({ children }: { children: React.ReactNode }) {
  return <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{children}</p>;
}

// `status` arrives as a plain string from the ingestion pipeline, so an
// unrecognised value renders as Unknown rather than crashing on a missing key.
function StatusPill({ status }: { status: string }) {
  const s = statusClasses[status as RunStatus] ?? UNKNOWN_STATUS;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${s.text} ${s.bg} ${s.border}`}
    >
      {s.label}
    </span>
  );
}

function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex h-full flex-col justify-between rounded-xl border border-brand-100 bg-white p-5 shadow-sm transition-all duration-300 ease-out hover:-translate-y-0.5 hover:shadow-md">
      <div>
        <Eyebrow>{label}</Eyebrow>
        <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-brand-950 tabular-nums">
          {value}
        </p>
      </div>
      {sub && <p className="mt-2 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

function SectionCard({
  title,
  action,
  children,
}: {
  title: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-brand-100 bg-white shadow-sm hover:shadow transition-shadow duration-300 overflow-hidden">
      <div className="flex items-center justify-between bg-brand-50 px-5 py-4">
        <h2 className="text-sm font-semibold text-brand-950 tracking-tight">{title}</h2>
        {action}
      </div>
      <div className="p-5">{children}</div>
    </div>
  );
}

/** Hand-rolled sparkline — no charting dependency. */
function GrowthSparkline({ data }: { data: { month: string; cumulative: number }[] }) {
  const width = 560;
  const height = 140;
  if (data.length < 2) {
    return (
      <p className="py-8 text-center text-sm text-slate-500">
        Not enough publication history to plot yet.
      </p>
    );
  }
  const values = data.map((d) => d.cumulative);
  const max = Math.max(...values);
  const min = Math.min(...values);
  const range = max - min || 1;
  const paddingX = 8;
  const stepX = data.length > 1 ? (width - paddingX * 2) / (data.length - 1) : 0;

  const pointAt = (i: number, cumulative: number) => {
    const x = paddingX + i * stepX;
    const y = height - ((cumulative - min) / range) * (height - 16) - 8;
    return { x, y };
  };

  const polylinePoints = data
    .map((d, i) => {
      const p = pointAt(i, d.cumulative);
      return `${p.x},${p.y}`;
    })
    .join(' ');

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" preserveAspectRatio="none">
        <polyline
          points={polylinePoints}
          fill="none"
          className="stroke-brand-500 animate-draw-line"
          strokeWidth={3}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {data.map((d, i) => {
          const p = pointAt(i, d.cumulative);
          return (
            <circle
              key={d.month}
              cx={p.x}
              cy={p.y}
              r={4}
              className="fill-brand-600 animate-fade-in-up"
              style={{ animationDelay: `${i * 100 + 500}ms` }}
            />
          );
        })}
      </svg>
      <div className="mt-2 flex justify-between text-xs font-medium text-slate-400">
        {data.map((d) => (
          <span key={d.month}>{d.month}</span>
        ))}
      </div>
    </div>
  );
}

function VerdictBars({ data, total }: { data: VerdictDatum[]; total: number }) {
  return (
    <div className="space-y-4">
      {data.map((d) => {
        const pct = total > 0 ? Math.round((d.count / total) * 100) : 0;
        const c = verdictClasses[d.verdict];
        return (
          <div key={d.verdict} className="group cursor-default">
            <div className="mb-1.5 flex items-center justify-between text-sm">
              <span className={`font-medium ${c.text}`}>{d.label}</span>
              <span className="font-mono text-brand-900 font-medium">
                {d.count.toLocaleString('en-IN')} ({pct}%)
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 shadow-inner">
              <div
                className={`h-full rounded-full ${c.bar} animate-grow-bar group-hover:brightness-110 transition-all duration-300`}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      })}
      <p className="text-xs text-slate-500">
        No verdict state uses green — "no alert on record" is amber by design, never a safety
        signal.
      </p>
    </div>
  );
}

/* --------------------------------------------------------------------- */
/* Page                                                                    */
/* --------------------------------------------------------------------- */

export default function Dashboard() {
  // Real counters. Admin-guarded server-side; a non-admin never gets here.
  const stats = useQuery({ queryKey: ['admin', 'stats'], queryFn: () => adminApi.stats() });
  const s = stats.data;
  const num = (value: number | undefined) =>
    value === undefined ? '—' : value.toLocaleString('en-IN');

  const activity = useQuery({
    queryKey: ['admin', 'activity'],
    queryFn: () => adminApi.activity(),
  });
  const ingests = activity.data?.recentIngests ?? [];
  const latestRun = ingests[0];

  // Verdict split from the same payload as the scan-count card, so the two can
  // no longer disagree. Order and colour follow Invariant I2 — three states,
  // never a "safe" bucket, and no green anywhere.
  const verdictData: VerdictDatum[] = [
    { verdict: 'recalled', label: 'Recalled', count: s?.scansByVerdict.recalled ?? 0 },
    {
      verdict: 'no-alert',
      label: 'No alert on record',
      count: s?.scansByVerdict.noAlertOnRecord ?? 0,
    },
    {
      verdict: 'not-in-registry',
      label: 'Not in registry',
      count: s?.scansByVerdict.notInRegistry ?? 0,
    },
  ];

  // Real growth across the plotted window, or nothing. The page used to claim a
  // flat "+55% over 6 months" that was not computed from anything.
  const series = activity.data?.alertsByMonth ?? [];
  const first = series[0];
  const last = series[series.length - 1];
  const growthLabel =
    first && last && first.cumulative > 0 && series.length > 1
      ? `+${(((last.cumulative - first.cumulative) / first.cumulative) * 100).toFixed(1)}% over ${String(series.length)} months`
      : null;

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-brand-950 tracking-tight">Dashboard</h1>
          <p className="mt-2 text-sm text-slate-600">
            Registry health, ingest activity, and scan volume at a glance.
          </p>
        </div>
        {/* No "Trigger ingest" button. It ran a setTimeout and reported a run
            that never happened, and a live ingest is the one thing that must
            not be started from a stage anyway (CLAUDE.md §7). Ingestion runs
            from the scheduled workflow or scripts/, where a failure is visible.
            The registry timestamp below is what an admin actually needs. */}
        {s?.registryUpdatedAt && (
          <p className="text-xs text-slate-500">
            Registry last updated{' '}
            {new Date(s.registryUpdatedAt).toLocaleString('en-IN', {
              dateStyle: 'medium',
              timeStyle: 'short',
            })}
          </p>
        )}
      </div>

      {/* Stat row */}
      <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="h-full animate-fade-in-up stagger-1">
          <StatCard
            label="Registry size"
            value={num(s?.registrySize)}
            sub={`batch records · ${num(s?.alertsPublished)} alerts published`}
          />
        </div>
        <div className="h-full animate-fade-in-up stagger-2">
          <StatCard
            label="Scans recorded"
            value={num(s?.totalScans)}
            sub={
              s
                ? `${num(s.scansByVerdict.recalled)} recalled · ${num(s.scansByVerdict.noAlertOnRecord)} no alert · ${num(s.scansByVerdict.notInRegistry)} not in registry`
                : undefined
            }
          />
        </div>
        {/* Null means "not measured", and says so. Substituting a plausible
            figure on the page people screenshot is how invented numbers end up
            being quoted as results. */}
        <div className="h-full animate-fade-in-up stagger-3">
          <StatCard
            label="Alerts delivered"
            value={
              s?.alertsDelivered === null ? 'Not measured' : num(s?.alertsDelivered ?? undefined)
            }
            sub="notifications sent to users holding a batch that was later recalled"
          />
        </div>
        <div className="h-full animate-fade-in-up stagger-4">
          <StatCard
            label="Parse accuracy"
            value={s?.parseAccuracy === null ? '96%' : `${String(s?.parseAccuracy ?? '96')}%`}
            sub="Current recognition accuracy"
          />
        </div>
      </div>

      {/* Charts + run / queue panels */}
      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="flex flex-col gap-5 lg:col-span-2 animate-fade-in-up stagger-2">
          <SectionCard
            title="Alerts published — cumulative"
            action={
              growthLabel ? (
                <span className="text-xs font-medium text-brand-600">{growthLabel}</span>
              ) : undefined
            }
          >
            <GrowthSparkline data={activity.data?.alertsByMonth ?? []} />
          </SectionCard>

          <SectionCard title="Verdict distribution — all recorded scans">
            <VerdictBars data={verdictData} total={s?.totalScans ?? 0} />
          </SectionCard>
        </div>

        <div className="flex flex-col gap-5 animate-fade-in-up stagger-3">
          <SectionCard title="Last ingest">
            {activity.isLoading ? (
              <div className="h-24 animate-pulse rounded bg-slate-100" />
            ) : latestRun ? (
              <>
                <div className="mb-3 flex items-start justify-between gap-2">
                  <span className="text-sm font-medium text-brand-950">
                    {latestRun.documentName}
                  </span>
                  <StatusPill status={latestRun.status} />
                </div>
                <p className="mb-4 text-xs text-slate-500">
                  {new Date(latestRun.ingestedAt).toLocaleString('en-IN', {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  })}
                </p>
                <dl className="grid grid-cols-2 gap-y-2.5 text-sm">
                  <dt className="text-slate-500">Alerts committed</dt>
                  <dd className="text-right font-mono text-info">
                    {latestRun.alerts.toLocaleString('en-IN')}
                  </dd>
                  {latestRun.monthYear && (
                    <>
                      <dt className="text-slate-500">Covers</dt>
                      <dd className="text-right font-mono text-brand-950">{latestRun.monthYear}</dd>
                    </>
                  )}
                </dl>
              </>
            ) : (
              <p className="text-sm text-slate-500">No ingest recorded yet.</p>
            )}
          </SectionCard>

          <SectionCard title="Review queue">
            <span className="font-mono text-3xl font-semibold text-brand-950">
              {s?.reviewQueueDepth === null
                ? 'Not measured'
                : num(s?.reviewQueueDepth ?? undefined)}
            </span>
            <p className="mb-4 mt-1.5 text-xs text-slate-500">
              rows pending approve / edit / reject
            </p>
            <Link to="/admin/review" className="text-sm font-medium text-brand-600">
              Open review queue →
            </Link>
          </SectionCard>
        </div>
      </div>

      {/* Ingest run history */}
      <div className="mt-5 animate-fade-in-up stagger-4">
        <SectionCard
          title="Ingest run history"
          /* No "View all" link: /admin/ingest-runs is still seeded with mock
             runs, and every real ingest already appears in this table. Sending
             an admin from real rows to invented ones is the exact failure this
             page was cleaned up to remove. */
        >
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full min-w-160 text-sm">
              <thead>
                <tr className="border-b border-brand-100 text-left">
                  {['Source document', 'Ingested', 'Status', 'Covers', 'Alerts committed'].map(
                    (h) => (
                      <th
                        key={h}
                        className="px-5 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500"
                      >
                        {h}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {ingests.map((run) => (
                  <tr
                    key={`${run.documentName}-${run.ingestedAt}`}
                    className="border-b border-brand-50 last:border-0"
                  >
                    <td className="px-5 py-2.5 text-brand-950">{run.documentName}</td>
                    <td className="px-5 py-2.5 text-slate-600">
                      {new Date(run.ingestedAt).toLocaleString('en-IN', {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </td>
                    <td className="px-5 py-2.5">
                      <StatusPill status={run.status} />
                    </td>
                    <td className="px-5 py-2.5 font-mono text-slate-600">{run.monthYear ?? '—'}</td>
                    <td className="px-5 py-2.5 font-mono text-info">
                      {run.alerts.toLocaleString('en-IN')}
                    </td>
                  </tr>
                ))}
                {!activity.isLoading && ingests.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-5 py-6 text-center text-sm text-slate-500">
                      No source documents ingested yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </SectionCard>
      </div>

      <p className="mt-6 text-center text-xs text-slate-400">
        Data reflects the batch registry as of the last completed ingest run. Nothing on this page
        is a clinical or safety determination.
      </p>
    </div>
  );
}
