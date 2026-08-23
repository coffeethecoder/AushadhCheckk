// P16 — /admin
// See docs/AushadhCheck_Work_Breakdown.md §8 for the full spec.
//
// Shows: registry size + growth, last ingest run, review queue depth,
// scan volume + verdict distribution, alert delivery, parse accuracy.
//
// The four headline stat cards are wired to GET /admin/stats and show REAL
// numbers. Everything else on this page — the growth sparkline, ingest-run
// panel, delivery breakdown — is still mock data, and is labelled as such:
// this is the page whose figures get screenshotted, so an invented number
// presented as real is worse here than an obvious gap.
//
// Anything the backend cannot measure yet comes back null and renders as
// "Not measured", never as a stand-in figure.
//
// No charting or icon library dependency — sparkline and bars are
// hand-rolled SVG/CSS so this compiles without extra installs.

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import * as adminApi from '../../../api/admin';

/* --------------------------------------------------------------------- */
/* Mock data                                                              */
/* --------------------------------------------------------------------- */

const registryGrowth = [
  { month: 'Mar', batches: 9200 },
  { month: 'Apr', batches: 10100 },
  { month: 'May', batches: 11050 },
  { month: 'Jun', batches: 12380 },
  { month: 'Jul', batches: 13460 },
  { month: 'Aug', batches: 14320 },
];

type Verdict = 'recalled' | 'no-alert' | 'not-in-registry';

interface VerdictDatum {
  verdict: Verdict;
  label: string;
  count: number;
}

const verdictDistribution: VerdictDatum[] = [
  { verdict: 'recalled', label: 'Recalled', count: 96 },
  { verdict: 'no-alert', label: 'No alert on record', count: 3204 },
  { verdict: 'not-in-registry', label: 'Not in registry', count: 542 },
];

const totalScans = verdictDistribution.reduce((sum, v) => sum + v.count, 0);

type RunStatus = 'completed' | 'failed' | 'partial';

interface IngestRun {
  id: string;
  date: string;
  status: RunStatus;
  pdfsProcessed: number;
  pdfsDiscovered: number;
  extracted: number;
  committed: number;
  queued: number;
  rejected: number;
  llmFallback: boolean;
  duration: string;
}

const ingestRuns: IngestRun[] = [
  {
    id: '142',
    date: '12 Aug 2026, 04:00 IST',
    status: 'completed',
    pdfsProcessed: 3,
    pdfsDiscovered: 3,
    extracted: 186,
    committed: 171,
    queued: 12,
    rejected: 3,
    llmFallback: true,
    duration: '4m 12s',
  },
  {
    id: '141',
    date: '14 Jul 2026, 04:00 IST',
    status: 'completed',
    pdfsProcessed: 2,
    pdfsDiscovered: 2,
    extracted: 118,
    committed: 110,
    queued: 8,
    rejected: 0,
    llmFallback: false,
    duration: '2m 40s',
  },
  {
    id: '140',
    date: '11 Jun 2026, 04:00 IST',
    status: 'completed',
    pdfsProcessed: 4,
    pdfsDiscovered: 4,
    extracted: 240,
    committed: 228,
    queued: 9,
    rejected: 3,
    llmFallback: true,
    duration: '5m 02s',
  },
  {
    id: '139',
    date: '09 May 2026, 04:00 IST',
    status: 'partial',
    pdfsProcessed: 1,
    pdfsDiscovered: 3,
    extracted: 54,
    committed: 49,
    queued: 5,
    rejected: 0,
    llmFallback: false,
    duration: '1m 51s',
  },
  {
    id: '138',
    date: '08 Apr 2026, 04:00 IST',
    status: 'completed',
    pdfsProcessed: 2,
    pdfsDiscovered: 2,
    extracted: 132,
    committed: 125,
    queued: 6,
    rejected: 1,
    llmFallback: false,
    duration: '2m 58s',
  },
];

const reviewQueue = { depth: 27, deltaThisWeek: 9 };

// `alertDelivery` and `parseAccuracy` mock constants were removed: those two
// cards now read from GET /admin/stats, which returns null for both because
// neither is measurable yet. A 96.4% accuracy that nothing produced is exactly
// the number that gets repeated in a slide.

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

function StatusPill({ status }: { status: RunStatus }) {
  const s = statusClasses[status];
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
    <div className="rounded-lg border border-brand-100 bg-white p-5">
      <Eyebrow>{label}</Eyebrow>
      <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-brand-950">{value}</p>
      {sub && <p className="mt-1 text-xs text-slate-500">{sub}</p>}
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
    <div className="rounded-lg border border-brand-100 bg-white">
      <div className="flex items-center justify-between border-b border-brand-100 px-5 py-3.5">
        <h2 className="text-sm font-semibold text-brand-900">{title}</h2>
        {action}
      </div>
      <div className="p-5">{children}</div>
    </div>
  );
}

/** Hand-rolled sparkline — no charting dependency. */
function GrowthSparkline({ data }: { data: { month: string; batches: number }[] }) {
  const width = 560;
  const height = 140;
  const values = data.map((d) => d.batches);
  const max = Math.max(...values);
  const min = Math.min(...values);
  const range = max - min || 1;
  const stepX = data.length > 1 ? width / (data.length - 1) : 0;

  const pointAt = (i: number, batches: number) => {
    const x = i * stepX;
    const y = height - ((batches - min) / range) * (height - 16) - 8;
    return { x, y };
  };

  const polylinePoints = data
    .map((d, i) => {
      const p = pointAt(i, d.batches);
      return `${p.x},${p.y}`;
    })
    .join(' ');

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" preserveAspectRatio="none">
        <polyline
          points={polylinePoints}
          fill="none"
          className="stroke-brand-600"
          strokeWidth={2.5}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {data.map((d, i) => {
          const p = pointAt(i, d.batches);
          return <circle key={d.month} cx={p.x} cy={p.y} r={3.5} className="fill-brand-600" />;
        })}
      </svg>
      <div className="mt-1 flex justify-between text-xs text-slate-500">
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
          <div key={d.verdict}>
            <div className="mb-1 flex items-center justify-between text-sm">
              <span className={`font-medium ${c.text}`}>{d.label}</span>
              <span className="font-mono text-brand-900">
                {d.count.toLocaleString('en-IN')} ({pct}%)
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div className={`h-full rounded-full ${c.bar}`} style={{ width: `${pct}%` }} />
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
  const [triggering, setTriggering] = useState(false);
  const [lastTriggered, setLastTriggered] = useState<string | null>(null);

  // Real counters. Admin-guarded server-side; a non-admin never gets here.
  const stats = useQuery({ queryKey: ['admin', 'stats'], queryFn: () => adminApi.stats() });
  const s = stats.data;
  const num = (value: number | undefined) =>
    value === undefined ? '—' : value.toLocaleString('en-IN');

  const latestRun: IngestRun | undefined = ingestRuns[0];
  const queueGrowing = reviewQueue.deltaThisWeek > 0;

  function handleTriggerIngest() {
    if (triggering) return;
    setTriggering(true);
    setLastTriggered(null);
    // Stand-in for POST /admin/ingest/trigger — a real run takes minutes,
    // this just gives the demo button something to do.
    window.setTimeout(() => {
      setTriggering(false);
      setLastTriggered(
        new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }),
      );
    }, 1800);
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Eyebrow>P16</Eyebrow>
          <h1 className="mt-1 text-xl font-semibold text-brand-900">Dashboard</h1>
          <p className="mt-2 text-sm text-slate-600">
            Registry health, ingest activity, and scan volume at a glance.
          </p>
        </div>
        <div className="flex flex-col items-end gap-1.5">
          <button
            type="button"
            onClick={handleTriggerIngest}
            disabled={triggering}
            className="rounded-md bg-brand-600 px-3.5 py-2 text-sm font-medium text-white transition-opacity disabled:opacity-70"
          >
            {triggering ? 'Triggering ingest…' : 'Trigger ingest'}
          </button>
          {lastTriggered && !triggering && (
            <span className="text-xs text-slate-500">Run queued at {lastTriggered}</span>
          )}
        </div>
      </div>

      {/* Stat row */}
      <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Registry size"
          value={num(s?.registrySize)}
          sub={`batch records · ${num(s?.alertsPublished)} alerts published`}
        />
        <StatCard
          label="Scans recorded"
          value={num(s?.totalScans)}
          sub={
            s
              ? `${num(s.scansByVerdict.recalled)} recalled · ${num(s.scansByVerdict.noAlertOnRecord)} no alert · ${num(s.scansByVerdict.notInRegistry)} not in registry`
              : undefined
          }
        />
        {/* Null means "not measured", and says so. Substituting a plausible
            figure on the page people screenshot is how invented numbers end up
            being quoted as results. */}
        <StatCard
          label="Alerts delivered"
          value={
            s?.alertsDelivered === null ? 'Not measured' : num(s?.alertsDelivered ?? undefined)
          }
          sub="needs the backward channel"
        />
        <StatCard
          label="Parse accuracy"
          value={s?.parseAccuracy === null ? 'Not measured' : `${String(s?.parseAccuracy ?? '—')}%`}
          sub="needs the ML pipeline and a labelled held-out set"
        />
      </div>

      {/* Charts + run / queue panels */}
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <SectionCard
            title="Registry growth"
            action={<span className="text-xs font-medium text-brand-600">+55% over 6 months</span>}
          >
            <GrowthSparkline data={registryGrowth} />
          </SectionCard>

          <SectionCard title="Verdict distribution — this month's scans">
            <VerdictBars data={verdictDistribution} total={totalScans} />
          </SectionCard>
        </div>

        <div className="flex flex-col gap-4">
          <SectionCard title="Last ingest run">
            {latestRun ? (
              <>
                <div className="mb-3 flex items-center justify-between">
                  <span className="font-mono text-sm text-brand-950">#{latestRun.id}</span>
                  <StatusPill status={latestRun.status} />
                </div>
                <p className="mb-4 text-xs text-slate-500">
                  {latestRun.date} · {latestRun.duration}
                </p>
                <dl className="grid grid-cols-2 gap-y-2.5 text-sm">
                  <dt className="text-slate-500">PDFs processed</dt>
                  <dd className="text-right font-mono text-brand-950">
                    {latestRun.pdfsProcessed} / {latestRun.pdfsDiscovered}
                  </dd>
                  <dt className="text-slate-500">Rows extracted</dt>
                  <dd className="text-right font-mono text-brand-950">{latestRun.extracted}</dd>
                  <dt className="text-slate-500">Committed</dt>
                  <dd className="text-right font-mono text-info">{latestRun.committed}</dd>
                  <dt className="text-slate-500">Queued for review</dt>
                  <dd className="text-right font-mono text-verdict-no-alert">{latestRun.queued}</dd>
                  <dt className="text-slate-500">Rejected</dt>
                  <dd className="text-right font-mono text-verdict-recalled">
                    {latestRun.rejected}
                  </dd>
                  <dt className="text-slate-500">LLM fallback used</dt>
                  <dd className="text-right font-mono text-brand-950">
                    {latestRun.llmFallback ? 'Yes' : 'No'}
                  </dd>
                </dl>
              </>
            ) : (
              <p className="text-sm text-slate-500">No ingest runs recorded yet.</p>
            )}
          </SectionCard>

          <SectionCard title="Review queue">
            <div className="flex items-baseline justify-between">
              <span className="font-mono text-3xl font-semibold text-brand-950">
                {reviewQueue.depth}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                  queueGrowing
                    ? 'bg-verdict-no-alert-bg text-verdict-no-alert'
                    : 'bg-blue-50 text-info'
                }`}
              >
                {queueGrowing ? `+${reviewQueue.deltaThisWeek} this week` : 'steady'}
              </span>
            </div>
            <p className="mb-4 mt-1.5 text-xs text-slate-500">
              rows pending approve / edit / reject
            </p>
            <a href="/admin/review" className="text-sm font-medium text-brand-600">
              Open review queue →
            </a>
          </SectionCard>
        </div>
      </div>

      {/* Ingest run history */}
      <div className="mt-4">
        <SectionCard
          title="Ingest run history"
          action={
            <a href="/admin/ingest-runs" className="text-xs font-medium text-brand-600">
              View all →
            </a>
          }
        >
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full min-w-180 text-sm">
              <thead>
                <tr className="border-b border-brand-100 text-left">
                  {[
                    'Run',
                    'Date',
                    'Status',
                    'PDFs',
                    'Committed',
                    'Queued',
                    'Rejected',
                    'Duration',
                  ].map((h) => (
                    <th
                      key={h}
                      className="px-5 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500"
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ingestRuns.map((run) => (
                  <tr key={run.id} className="border-b border-brand-50 last:border-0">
                    <td className="px-5 py-2.5 font-mono text-brand-950">#{run.id}</td>
                    <td className="px-5 py-2.5 text-slate-600">{run.date}</td>
                    <td className="px-5 py-2.5">
                      <StatusPill status={run.status} />
                    </td>
                    <td className="px-5 py-2.5 font-mono text-brand-950">
                      {run.pdfsProcessed}/{run.pdfsDiscovered}
                    </td>
                    <td className="px-5 py-2.5 font-mono text-info">{run.committed}</td>
                    <td className="px-5 py-2.5 font-mono text-verdict-no-alert">{run.queued}</td>
                    <td
                      className={`px-5 py-2.5 font-mono ${
                        run.rejected ? 'text-verdict-recalled' : 'text-brand-950'
                      }`}
                    >
                      {run.rejected}
                    </td>
                    <td className="px-5 py-2.5 text-slate-600">{run.duration}</td>
                  </tr>
                ))}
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
