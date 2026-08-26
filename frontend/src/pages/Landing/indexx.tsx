// P1 — Landing / Home · /
//
// AushadhCheck landing page.
// Guest scanning is allowed: the core flow is never gated behind signup.

import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';

import {
  ArrowRight,
  Camera,
  FileSearch,
  Info,
  Keyboard,
  Layers,
  MapPin,
  Search,
  Store,
  TrendingUp,
  User,
} from 'lucide-react';

import {
  ResponsiveContainer,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts';

import * as registryApi from '../../api/registry';

import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';

import {
  Card,
  CardHeader,
  CardTitle,
} from '../../components/ui/Card';

/* =========================================================
   HELPERS
========================================================= */

function formatCount(value: number): string {
  return new Intl.NumberFormat('en-IN').format(value);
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
   TYPES
========================================================= */

interface MonthlyItem {
  month: string;
  recalls: number;
  flaggedBatches?: number;
  rate?: string;
}

interface StateItem {
  state: string;
  recalls: number;
  share?: string;
  hub?: string;
}

interface ZoneItem {
  zone: string;
  recalls: number;
  percentage?: number;
  description?: string;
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

function StatCard({
  icon: Icon,
  value,
  label,
  description,
}: StatCardProps) {
  return (
    <Card className="group relative overflow-hidden border-slate-200 bg-white p-5 transition-all duration-200 hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <dd className="text-2xl font-semibold tracking-tight text-brand-900">
            {value}
          </dd>

          <dt className="mt-1 text-sm font-medium text-slate-700">
            {label}
          </dt>

          {description && (
            <p className="mt-1 text-xs text-slate-500">
              {description}
            </p>
          )}
        </div>

        {/* Minimal transparent icon */}
        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg">
          <Icon
            aria-hidden
            className="size-5 text-brand-700 transition-transform duration-200 group-hover:scale-110"
          />
        </div>
      </div>
    </Card>
  );
}

/* =========================================================
   STATS STRIP
========================================================= */

function StatsStrip() {
  const { t } = useTranslation();

  const {
    data,
    isPending,
    isError,
  } = useQuery({
    queryKey: ['registry', 'stats'],
    queryFn: () => registryApi.stats(),
  });

  return (
    <section
      aria-labelledby="stats-title"
      className="border-y border-slate-200 bg-slate-50/50"
    >
      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">

        {/* Section heading */}
        <div className="mb-7">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-brand-700">
            AushadhCheck
          </p>

          <h2
            id="stats-title"
            className="mt-1 text-xl font-semibold tracking-tight text-brand-900"
          >
            Registry at a glance
          </h2>

          <p className="mt-2 max-w-2xl text-sm text-slate-600">
            Live regulatory data, verification performance and platform
            capabilities in one place.
          </p>
        </div>

        {/* =================================================
            SIX STAT CARDS
        ================================================= */}

        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">

          {/* 1 — LIVE REGISTRY */}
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

          {/* 2 — LIVE RECALL ALERTS */}
          <StatCard
            icon={Info}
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

          {/* 3 — SCANS */}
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

          {/* 4 — OCR ACCURACY */}
          <StatCard
            icon={TrendingUp}
            value="78%"
            label="OCR Model Accuracy"
            description="Current recognition accuracy"
          />

          {/* 5 — DATA COVERAGE */}
          <StatCard
            icon={FileSearch}
            value="2019–Present"
            label="Recall Data Coverage"
            description="Historical CDSCO recall data"
          />

          {/* 6 — VERIFICATION SPEED */}
          <StatCard
            icon={Search}
            value="< 2 sec"
            label="Batch Verification"
            description="Typical verification response"
          />

        </dl>

        {/* Last updated */}
        {data && (
          <p className="mt-5 text-xs text-slate-500">
            {t('landing.stats.updated', {
              date: formatDate(data.registryUpdatedAt),
            })}
          </p>
        )}

        {isError && (
          <p className="mt-3 text-xs text-slate-500">
            {t('common.unreachable')}
          </p>
        )}
      </div>
    </section>
  );
}

/* =========================================================
   MONTHLY TOOLTIP
========================================================= */

function MonthlyTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ payload: MonthlyItem }>;
  label?: string;
}) {
  const data =
    active && payload && payload.length > 0
      ? payload[0]?.payload
      : undefined;

  if (!data) {
    return null;
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-md">
      <p className="font-medium text-brand-900">
        {label}
      </p>

      <div className="mt-2 space-y-1 text-xs">
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-slate-600">
            <span className="size-2 rounded-full bg-brand-700" />
            Recalls Published:
          </span>

          <span className="font-semibold text-brand-900">
            {formatCount(data.recalls)}
          </span>
        </div>

        <div className="border-t border-slate-100 pt-1 text-[11px] text-slate-500">
          Failure rate:{' '}
          <span className="font-medium text-slate-700">
            {data.rate ?? '—'}
          </span>
        </div>
      </div>
    </div>
  );
}

/* =========================================================
   STATE TOOLTIP
========================================================= */

function StateTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: StateItem }>;
}) {
  const data =
    active && payload && payload.length > 0
      ? payload[0]?.payload
      : undefined;

  if (!data) {
    return null;
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-md">
      <p className="font-medium text-brand-900">
        {data.state}
      </p>

      {data.hub && (
        <p className="text-xs text-slate-500">
          {data.hub}
        </p>
      )}

      <div className="mt-2 space-y-1 text-xs">
        <div className="flex justify-between gap-4">
          <span className="text-slate-600">
            Total Recalls:
          </span>

          <span className="font-semibold text-brand-900">
            {formatCount(data.recalls)}
          </span>
        </div>

        <div className="flex justify-between gap-4">
          <span className="text-slate-600">
            National Share:
          </span>

          <span className="font-semibold text-brand-700">
            {data.share ?? '—'}
          </span>
        </div>
      </div>
    </div>
  );
}

/* =========================================================
   ZONE TOOLTIP
========================================================= */

function ZoneTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: ZoneItem }>;
}) {
  const item =
    active && payload && payload.length > 0
      ? payload[0]?.payload
      : undefined;

  if (!item) {
    return null;
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-md">
      <p className="font-medium text-brand-900">
        {item.zone}
      </p>

      {item.description && (
        <p className="text-xs text-slate-500">
          {item.description}
        </p>
      )}

      <div className="mt-2 text-xs font-semibold text-brand-900">
        {formatCount(item.recalls)} Recalls
        {item.percentage !== undefined
          ? ` (${item.percentage}%)`
          : ''}
      </div>
    </div>
  );
}

/* =========================================================
   RECALL ANALYTICS
========================================================= */

function RecallAnalytics() {
  const [activeTab, setActiveTab] = useState<
    'monthly' | 'state' | 'zone'
  >('monthly');

  const [selectedYear, setSelectedYear] = useState<
    'all' | '2026' | '2025'
  >('all');

  const {
    data,
    isPending,
    isError,
  } = useQuery({
    queryKey: ['registry', 'recall-stats'],
    queryFn: () => registryApi.recallStats(),
  });

  /* =====================================================
     MONTHLY DATA

     IMPORTANT:
     The API type already provides `recalls`.
     Do NOT use `item.count`.
  ===================================================== */

  const monthlyData = useMemo<MonthlyItem[]>(() => {
  if (!data?.monthly || !Array.isArray(data.monthly)) {
    return [];
  }

  console.log('RECALL API RESPONSE:', data);
  console.log('MONTHLY DATA:', data.monthly);

  return data.monthly
    .map((item) => {
      const recalls = Number(item.count) || 0;

      return {
        month: String(item.month ?? ''),
        recalls,
        flaggedBatches: recalls,
        rate: '—',
      };
    })
    .filter((item) => item.month);
}, [data]);

  /* =====================================================
     YEAR FILTER
  ===================================================== */

  const filteredMonthlyData = useMemo(() => {
    if (selectedYear === 'all') {
      return monthlyData;
    }

    return monthlyData.filter((item) => {
      const month = item.month.toLowerCase();

      if (selectedYear === '2026') {
        return (
          month.includes('26') ||
          month.includes('2026')
        );
      }

      if (selectedYear === '2025') {
        return (
          month.includes('25') ||
          month.includes('2025')
        );
      }

      return true;
    });
  }, [monthlyData, selectedYear]);

  /* =====================================================
     STATE DATA

     IMPORTANT:
     The API type already provides `recalls`.
     Do NOT use `item.count`.
     Do NOT use `item.zone`.
  ===================================================== */

const stateData = useMemo<StateItem[]>(() => {
  if (!data?.byState || !Array.isArray(data.byState)) {
    return [];
  }

  return data.byState
    .map((item) => {
      const recalls = Number(item.count) || 0;

      return {
        state: item.state,
        recalls,
        share: data.totalAlerts
          ? `${((recalls / data.totalAlerts) * 100).toFixed(1)}%`
          : '0%',
        hub: item.zone ?? 'Reporting region',
      };
    })
    .sort((a, b) => b.recalls - a.recalls)
    .slice(0, 10);
}, [data]);

  /* =====================================================
     ZONE DATA

     IMPORTANT:
     The API type already provides `recalls`.
  ===================================================== */

  const zoneData = useMemo<ZoneItem[]>(() => {
  if (!data?.byZone || !Array.isArray(data.byZone)) {
    return [];
  }

  return data.byZone
    .map((item) => {
      const recalls = Number(item.count) || 0;

      return {
        zone: item.zone,
        recalls,
        percentage: data.totalAlerts
          ? Number(
              ((recalls / data.totalAlerts) * 100).toFixed(1)
            )
          : 0,
        description:
          `Geographic grouping based on ${item.zone} region.`,
      };
    })
    .sort((a, b) => b.recalls - a.recalls);
}, [data]);

  /* =====================================================
     KPI CALCULATIONS
  ===================================================== */

  const totalMonthlyRecalls =
    filteredMonthlyData.reduce(
      (total, item) => total + item.recalls,
      0
    );

  const avgMonthlyRecalls =
    filteredMonthlyData.length > 0
      ? Math.round(
          totalMonthlyRecalls /
            filteredMonthlyData.length
        )
      : 0;

  const peakMonth =
    filteredMonthlyData.length > 0
      ? [...filteredMonthlyData].sort(
          (a, b) => b.recalls - a.recalls
        )[0]
      : undefined;

  const topState = stateData[0];
  console.log('Recall analytics data:', data);
  console.log('Monthly data:', monthlyData);
  console.log('Filtered monthly data:', filteredMonthlyData);
  console.log('State data:', stateData);
  console.log('Zone data:', zoneData);

  /* =====================================================
     LOADING
  ===================================================== */

  if (isPending) {
    return (
      <section className="mt-14">
        <Card className="p-8">
          <div className="flex items-center gap-3">
            <div className="size-5 animate-spin rounded-full border-2 border-slate-200 border-t-brand-900" />

            <div>
              <h2 className="font-semibold text-brand-900">
                Loading recall analytics...
              </h2>

              <p className="mt-1 text-sm text-slate-500">
                Fetching live CDSCO recall statistics.
              </p>
            </div>
          </div>
        </Card>
      </section>
    );
  }

  /* =====================================================
     ERROR
  ===================================================== */

  if (isError || !data) {
    return (
      <section className="mt-14">
        <Card className="border-slate-200 bg-slate-50 p-6">
          <div className="flex items-start gap-3">
            <Info className="mt-0.5 size-5 shrink-0 text-brand-700" />

            <div>
              <h2 className="font-semibold text-slate-900">
                Recall analytics unavailable
              </h2>

              <p className="mt-1 text-sm text-slate-600">
                Unable to connect to the recall statistics API.
              </p>

              <p className="mt-2 text-xs text-slate-500">
                Make sure the backend is running on localhost:8000.
              </p>
            </div>
          </div>
        </Card>
      </section>
    );
  }

  /* =====================================================
     MAIN ANALYTICS UI
  ===================================================== */

  return (
    <section
      aria-labelledby="recall-analytics-title"
      className="mt-14"
    >
      {/* HEADER */}

      <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-brand-700">
            Registry Insights
          </p>

          <h2
            id="recall-analytics-title"
            className="mt-1 text-2xl font-semibold tracking-tight text-brand-900"
          >
            Recall trends across India
          </h2>

          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            Explore live CDSCO recall activity and understand
            how NSQ alerts are distributed across monthly
            publication cycles, states and geographic zones.
          </p>
        </div>

        {/* TABS */}

        <div
          className="inline-flex w-fit rounded-lg border border-slate-200 bg-white p-1"
          role="tablist"
          aria-label="Recall trends views"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'monthly'}
            onClick={() => setActiveTab('monthly')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === 'monthly'
                ? 'bg-brand-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <TrendingUp className="size-3.5" />
            Monthly
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'state'}
            onClick={() => setActiveTab('state')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === 'state'
                ? 'bg-brand-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <MapPin className="size-3.5" />
            State
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'zone'}
            onClick={() => setActiveTab('zone')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === 'zone'
                ? 'bg-brand-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Layers className="size-3.5" />
            Zone
          </button>
        </div>
      </div>

      {/* =================================================
          ANALYTICS KPI CARDS
      ================================================= */}

      <dl className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4">

        <Card className="p-5">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Total Alerts
          </dt>

          <dd className="mt-1 text-2xl font-semibold tabular-nums tracking-tight text-brand-900">
            {formatCount(data.totalAlerts)}
          </dd>

          <p className="mt-1 text-xs text-slate-500">
            Live registry alerts
          </p>
        </Card>

        <Card className="p-5">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Monthly Average
          </dt>

          <dd className="mt-1 text-2xl font-semibold tabular-nums tracking-tight text-brand-900">
            {formatCount(avgMonthlyRecalls)}
          </dd>

          <p className="mt-1 text-xs text-slate-500">
            Alerts per month
          </p>
        </Card>

        <Card className="p-5">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Peak Month
          </dt>

          <dd className="mt-1 text-2xl font-semibold tracking-tight text-brand-900">
            {peakMonth?.month ?? '—'}
          </dd>

          <p className="mt-1 text-xs text-slate-500">
            {peakMonth
              ? `${formatCount(
                  peakMonth.recalls
                )} alerts`
              : 'No data'}
          </p>
        </Card>

        <Card className="p-5">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Top State
          </dt>

          <dd className="mt-1 truncate text-xl font-semibold tracking-tight text-brand-900">
            {topState?.state ?? '—'}
          </dd>

          <p className="mt-1 text-xs text-slate-500">
            {topState?.share ?? '—'} of national alerts
          </p>
        </Card>

      </dl>

      {/* =================================================
          CHART AREA
      ================================================= */}

      <div className="mt-6">

        {/* =================================================
            MONTHLY
        ================================================= */}

        {activeTab === 'monthly' && (
          <Card className="overflow-hidden">

            <div className="flex flex-col gap-4 border-b border-slate-100 p-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="font-semibold text-brand-900">
                  Monthly recall alerts
                </h3>

                <p className="mt-1 text-sm text-slate-500">
                  Live monthly recall counts from the CDSCO
                  registry.
                </p>
              </div>

              {/* YEAR FILTER */}

              <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1 text-xs">
                {(['all', '2026', '2025'] as const).map(
                  (year) => (
                    <button
                      key={year}
                      type="button"
                      onClick={() =>
                        setSelectedYear(year)
                      }
                      className={`rounded px-2.5 py-1 font-medium transition ${
                        selectedYear === year
                          ? 'bg-white text-brand-900 shadow-sm'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {year === 'all'
                        ? 'Last 12 Mo'
                        : year}
                    </button>
                  )
                )}
              </div>
            </div>

            <div className="h-[340px] w-full p-4 sm:p-5">

              {filteredMonthlyData.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-slate-500">
                  No monthly recall data available.
                </div>
              ) : (
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                >
                  <AreaChart
                    data={filteredMonthlyData}
                    margin={{
                      top: 20,
                      right: 20,
                      left: 10,
                      bottom: 10,
                    }}
>
                    <defs>
                      <linearGradient
                        id="brandRecallGradient"
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop
                          offset="5%"
                          stopColor="#14532d"
                          stopOpacity={0.18}
                        />

                        <stop
                          offset="95%"
                          stopColor="#14532d"
                          stopOpacity={0}
                        />
                      </linearGradient>
                    </defs>

                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#e2e8f0"
                      vertical={false}
                    />

                    <XAxis
                      dataKey="month"
                      tick={{
                        fontSize: 12,
                        fill: '#64748b',
                      }}
                      tickLine={false}
                      axisLine={{
                        stroke: '#cbd5e1',
                      }}
                    />

                    <YAxis
                          type="number"
                          dataKey="recalls"
                          allowDecimals={false}
                          domain={[0, 'auto']}
                          tick={{
                            fontSize: 12,
                            fill: '#64748b',
                          }}
                          tickLine={false}
                          axisLine={{
                            stroke: '#cbd5e1',
                          }}
                    />

                    <Tooltip
                      content={<MonthlyTooltip />}
                    />

                    <Area
                      type="monotone"
                      dataKey="recalls"
                      name="Recalls Published"
                      stroke="#14532d"
                      strokeWidth={2.5}
                      fillOpacity={1}
                      fill="url(#brandRecallGradient)"
                      dot={{
                        r: 4,
                        fill: '#14532d',
                        strokeWidth: 2,
                        stroke: '#ffffff',
                      }}
                      activeDot={{
                        r: 6,
                        fill: '#14532d',
                        stroke: '#ffffff',
                        strokeWidth: 2,
                      }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}

            </div>
          </Card>
        )}

        {/* =================================================
            STATE
        ================================================= */}

        {activeTab === 'state' && (
          <div className="grid gap-6 lg:grid-cols-12">

            <Card className="lg:col-span-8">

              <div className="mb-4">
                <h3 className="font-semibold text-brand-900">
                  State-wise recalls
                </h3>

                <p className="mt-1 text-sm text-slate-500">
                  Live NSQ alerts grouped by state.
                </p>
              </div>

              <div className="h-[420px] w-full">

                {stateData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-sm text-slate-500">
                    No state data available.
                  </div>
                ) : (
                  <ResponsiveContainer
                    width="100%"
                    height="100%"
                  >
                    <BarChart
                      data={stateData}
                      layout="vertical"
                      margin={{
                        top: 5,
                        right: 30,
                        left: 10,
                        bottom: 5,
                      }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="#e2e8f0"
                        horizontal={false}
                      />

                      <XAxis
                        type="number"
                        tick={{
                          fontSize: 11,
                          fill: '#64748b',
                        }}
                        tickLine={false}
                        axisLine={{
                          stroke: '#cbd5e1',
                        }}
                      />

                      <YAxis
                        type="category"
                        dataKey="state"
                        width={125}
                        tick={{
                          fontSize: 11,
                          fill: '#14532d',
                          fontWeight: 500,
                        }}
                        tickLine={false}
                        axisLine={{
                          stroke: '#cbd5e1',
                        }}
                      />

                      <Tooltip
                        content={<StateTooltip />}
                      />

                      <Bar
                        dataKey="recalls"
                        name="Recall Alerts"
                        fill="#14532d"
                        radius={[0, 4, 4, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                )}

              </div>
            </Card>

            {/* TOP STATES */}

            <div className="space-y-4 lg:col-span-4">

              <Card>
                <h4 className="font-medium text-brand-900">
                  Top reporting states
                </h4>

                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  States are ranked using live recall
                  records returned by the backend registry.
                </p>

                <div className="mt-4 space-y-3">
                  {stateData
                    .slice(0, 5)
                    .map((state) => (
                      <div
                        key={state.state}
                        className="space-y-1"
                      >
                        <div className="flex justify-between text-xs font-medium">
                          <span className="text-slate-700">
                            {state.state}
                          </span>

                          <span className="text-brand-900">
                            {formatCount(
                              state.recalls
                            )}
                          </span>
                        </div>

                        <div className="h-1.5 w-full rounded-full bg-slate-100">
                          <div
                            className="h-1.5 rounded-full bg-brand-700"
                            style={{
                              width: `${
                                Math.min(
                                  100,
                                  topState
                                    ? (state.recalls /
                                        topState.recalls) *
                                        100
                                    : 0
                                )
                              }%`,
                            }}
                          />
                        </div>
                      </div>
                    ))}
                </div>
              </Card>

              <aside className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs">
                <div className="flex items-center gap-1.5 font-medium text-brand-900">
                  <Info className="size-4 shrink-0 text-brand-700" />
                  Regulatory Source Note
                </div>

                <p className="mt-1.5 leading-relaxed text-slate-700">
                  State classification is derived from the
                  CDSCO registry records returned by the
                  backend.
                </p>
              </aside>

            </div>
          </div>
        )}

        {/* =================================================
            ZONE
        ================================================= */}

        {activeTab === 'zone' && (
          <div className="grid gap-6 lg:grid-cols-12">

            <Card className="lg:col-span-7">

              <div className="mb-4">
                <h3 className="font-semibold text-brand-900">
                  Zone-wise recalls
                </h3>

                <p className="mt-1 text-sm text-slate-500">
                  Live NSQ alerts grouped by geographic zone.
                </p>
              </div>

              <div className="h-[340px] w-full">

                {zoneData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-sm text-slate-500">
                    No zone data available.
                  </div>
                ) : (
                  <ResponsiveContainer
                    width="100%"
                    height="100%"
                  >
                    <BarChart
                      data={zoneData}
                      margin={{
                        top: 10,
                        right: 10,
                        left: 0,
                        bottom: 5,
                      }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="#e2e8f0"
                        vertical={false}
                      />

                      <XAxis
                        dataKey="zone"
                        tick={{
                          fontSize: 11,
                          fill: '#64748b',
                        }}
                        tickLine={false}
                      />

                      <YAxis
                        allowDecimals={false}
                        tick={{
                          fontSize: 11,
                          fill: '#64748b',
                        }}
                        tickLine={false}
                      />

                      <Tooltip
                        content={<ZoneTooltip />}
                      />

                      <Bar
                        dataKey="recalls"
                        name="Recalls"
                        fill="#14532d"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                )}

              </div>
            </Card>

            {/* ZONE DETAILS */}

            <div className="space-y-3 lg:col-span-5">

              {zoneData.map((zone) => (
                <Card
                  key={zone.zone}
                  className="p-4"
                >
                  <div className="flex items-center justify-between gap-3">

                    <span className="font-medium text-brand-900">
                      {zone.zone}
                    </span>

                    <span className="rounded-md bg-brand-50 px-2 py-0.5 text-xs font-semibold text-brand-900">
                      {zone.percentage ?? 0}%
                    </span>

                  </div>

                  <p className="mt-1 text-xs text-slate-500">
                    {zone.description}
                  </p>

                  <div className="mt-2 flex items-center justify-between text-xs">
                    <span className="text-slate-600">
                      Total Recall Volume:
                    </span>

                    <span className="font-medium text-brand-900">
                      {formatCount(zone.recalls)} alerts
                    </span>
                  </div>
                </Card>
              ))}

            </div>
          </div>
        )}
      </div>

      <p className="mt-4 text-xs text-slate-500">
        Geographic groupings are based on the state and
        zone information returned by the AushadhCheck
        registry API.
      </p>
    </section>
  );
}

/* =========================================================
   RECENT ALERTS
========================================================= */

function RecentAlerts() {
  const { t } = useTranslation();

  const {
    data,
    isPending,
    isError,
  } = useQuery({
    queryKey: ['registry', 'recent'],
    queryFn: () => registryApi.recentAlerts(5),
  });

  return (
    <Card flush>

      <CardHeader>
        <CardTitle>
          {t('landing.recent.title')}
        </CardTitle>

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
            <li
              key={row}
              className="p-5"
            >
              <span className="block h-4 w-2/3 animate-pulse rounded bg-slate-200" />

              <span className="mt-2 block h-3 w-1/2 animate-pulse rounded bg-slate-100" />
            </li>
          ))}
        </ul>
      )}

      {/* ERROR */}

      {isError && (
        <p className="p-5 text-sm text-slate-600">
          {t('common.unreachable')}
        </p>
      )}

      {/* EMPTY */}

      {data && data.length === 0 && (
        <p className="p-5 text-sm text-slate-600">
          {t('landing.recent.empty')}
        </p>
      )}

      {/* DATA */}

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

                    <span className="font-medium text-brand-900">
                      {record.drugName}
                    </span>

                    <Badge tone="recalled">
                      Not of Standard Quality
                    </Badge>

                  </div>

                  <p className="mt-1 truncate text-sm text-slate-600">
                    {t('landing.recent.batch')}{' '}
                    {record.batchNumber}
                    {' · '}
                    {t('landing.recent.manufacturer')}{' '}
                    {record.manufacturer}
                  </p>

                </div>

                <span className="shrink-0 text-sm text-slate-500">
                  {formatDate(
                    record.alertPublishedAt
                  )}
                </span>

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

  const steps = [
    {
      icon: Camera,
      titleKey: 'landing.how.step1Title',
      bodyKey: 'landing.how.step1Body',
    },
    {
      icon: FileSearch,
      titleKey: 'landing.how.step2Title',
      bodyKey: 'landing.how.step2Body',
    },
    {
      icon: ArrowRight,
      titleKey: 'landing.how.step3Title',
      bodyKey: 'landing.how.step3Body',
    },
  ];

  return (
    <>
      {/* =================================================
          HERO
      ================================================= */}

      <section className="bg-brand-900">

        <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20">

          <h1 className="max-w-3xl">

            <span className="block text-4xl font-semibold tracking-tight text-white sm:text-5xl">
              {t('app.name')}
            </span>

            <span className="mt-3 block text-lg font-normal text-brand-100 sm:text-xl">
              {t('landing.what')}
            </span>

          </h1>

          <p className="mt-6 max-w-2xl text-base leading-7 text-brand-100">
            {t('landing.subhead')}
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">

            <Link to="/scan">
              <Button
                size="lg"
                variant="secondary"
              >
                <Camera
                  aria-hidden
                  className="size-5"
                />

                {t('landing.ctaScan')}
              </Button>
            </Link>

            <Link to="/registry">
              <Button
                size="lg"
                variant="ghost"
                className="text-white hover:bg-white/10 focus-visible:outline-white"
              >
                <Search
                  aria-hidden
                  className="size-5"
                />

                {t('landing.ctaRegistry')}
              </Button>
            </Link>

          </div>

          <p className="mt-4 text-sm text-brand-100">
            {t('landing.guestNote')}
          </p>

        </div>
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

        <RecallAnalytics />

        {/* =================================================
            HOW IT WORKS
        ================================================= */}

        <section
          aria-labelledby="how-title"
          className="mt-16"
        >

          <h2
            id="how-title"
            className="text-lg font-semibold text-brand-900"
          >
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
                        <Icon
                          aria-hidden
                          className="size-5"
                        />
                      </span>

                      <span className="text-xs font-medium uppercase tracking-wide text-slate-500">
                        Step {index + 1}
                      </span>

                    </div>

                    <h3 className="mt-3 font-medium text-brand-900">
                      {t(step.titleKey)}
                    </h3>

                    <p className="mt-1 text-sm text-slate-600">
                      {t(step.bodyKey)}
                    </p>

                  </Card>
                </li>
              );
            })}

          </ol>
        </section>

        {/* =================================================
            ROLE SPLIT
        ================================================= */}

        <section
          aria-labelledby="roles-title"
          className="mt-12"
        >

          <h2
            id="roles-title"
            className="text-lg font-semibold text-brand-900"
          >
            {t('landing.roles.title')}
          </h2>

          <div className="mt-5 grid gap-4 md:grid-cols-2">

            {/* PATIENT */}

            <Card className="flex h-full flex-col">

              <User
                aria-hidden
                className="size-6 text-brand-900"
              />

              <h3 className="mt-3 font-medium text-brand-900">
                {t('landing.roles.patientTitle')}
              </h3>

              <p className="mt-1 flex-1 text-sm text-slate-600">
                {t('landing.roles.patientBody')}
              </p>

              <Link
                to="/scan"
                className="mt-4"
              >
                <Button
                  variant="secondary"
                  className="w-full sm:w-auto"
                >
                  {t('landing.roles.patientCta')}
                </Button>
              </Link>

            </Card>

            {/* PHARMACIST */}

            <Card className="flex h-full flex-col">

              <Store
                aria-hidden
                className="size-6 text-brand-900"
              />

              <h3 className="mt-3 font-medium text-brand-900">
                {t('landing.roles.pharmacistTitle')}
              </h3>

              <p className="mt-1 flex-1 text-sm text-slate-600">
                {t('landing.roles.pharmacistBody')}
              </p>

              <Link
                to="/register"
                className="mt-4"
              >
                <Button
                  variant="secondary"
                  className="w-full sm:w-auto"
                >
                  {t('landing.roles.pharmacistCta')}
                </Button>
              </Link>

            </Card>

          </div>
        </section>

        {/* =================================================
            RECENT ALERTS + LIMITATIONS
        ================================================= */}

        <div className="mt-12 grid gap-4 lg:grid-cols-5">

          {/* RECENT ALERTS */}

          <div className="lg:col-span-3">
            <RecentAlerts />
          </div>

          {/* LIMITATIONS */}

          <aside className="lg:col-span-2">

            <Card className="h-full border-slate-200 bg-slate-50">

              <div className="flex items-center gap-2">

                <Keyboard
                  aria-hidden
                  className="size-5 text-brand-700"
                />

                <h2 className="font-semibold text-brand-900">
                  {t('landing.limits.title')}
                </h2>

              </div>

              <p className="mt-3 text-sm text-slate-700">
                {t('landing.limits.body')}
              </p>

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