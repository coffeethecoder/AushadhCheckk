// P12 — Pharmacist Dashboard  ·  /pharmacy
//
// DESKTOP-FIRST. §7 is explicit that this is a different layout, not a
// stretched mobile view — a pharmacist uses it at a counter on a real screen,
// so it is a wide multi-column grid rather than a single column.
//
// The flagged-stock panel comes first and takes the most space, because §8 says
// that is what a pharmacist opens the app for. Everything else is secondary.
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Camera,
  ClipboardList,
  FileSpreadsheet,
  HelpCircle,
  Package,
  Receipt,
  ShieldCheck,
} from 'lucide-react';
import * as inventoryApi from '../../../api/inventory';
import type { InventoryItem } from '../../../api/types';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader, CardTitle } from '../../../components/ui/Card';
import { useAuth } from '../../../contexts/AuthContext';
import { formatCount, formatDate } from '../../../lib/format';

function StatTile({
  value,
  label,
  tone = 'neutral',
  icon: Icon,
}: {
  value: string;
  label: string;
  tone?: 'neutral' | 'warning' | 'alert';
  icon: typeof Package;
}) {
  // The verdict tokens, not approximations of them. These three tones ARE the
  // three verdict states counted up — flagged stock is `recalled`, stock with no
  // published alert is `no_alert_on_record`. Rose/amber/sky rendered those same
  // meanings in slightly different colours from the ones the scan result uses,
  // which teaches two colour vocabularies for one idea (I2).
  const styles =
    tone === 'alert'
      ? 'border-verdict-recalled-border bg-verdict-recalled-bg'
      : tone === 'warning'
        ? 'border-verdict-no-alert-border bg-verdict-no-alert-bg'
        : 'border-verdict-not-in-registry-border bg-verdict-not-in-registry-bg';
  return (
    <Card
      className={`h-full min-h-[135px] rounded-2xl p-6 shadow-[0_8px_24px_rgba(15,23,42,0.04)] ${styles}`}
    >
      <div className="flex h-full items-start justify-between gap-3">
        <div>
          <p className="text-4xl font-bold tabular-nums tracking-tight text-brand-900">{value}</p>

          <p className="mt-2 text-base text-slate-600">{label}</p>
        </div>

        <Icon
          aria-hidden
          className={`size-6 shrink-0 ${
            tone === 'alert'
              ? 'text-verdict-recalled'
              : tone === 'warning'
                ? 'text-verdict-no-alert'
                : 'text-verdict-not-in-registry'
          }`}
        />
      </div>
    </Card>
  );
}

function FlaggedRow({ item }: { item: InventoryItem }) {
  const { t } = useTranslation();

  return (
    <li className="flex flex-wrap items-start justify-between gap-3 p-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-brand-900">{item.drugName}</span>
          {item.action !== 'none' && (
            <Badge tone="neutral">{t(`pharmacy.flagged.action.${item.action}`)}</Badge>
          )}
        </div>
        <p className="mt-1 text-sm text-slate-600">
          {item.batchNumber} · {item.manufacturer} ·{' '}
          {t('pharmacy.flagged.quantity', { count: formatCount(item.quantity) })}
        </p>
        {item.nsqReason && <p className="mt-1 text-sm text-verdict-recalled">{item.nsqReason}</p>}
      </div>

      {/* Straight to the registry record, so the pharmacist can check the
          source document rather than take our word for it (I7). */}
      {item.batchId && (
        <Link
          to={`/batch/${item.batchId}`}
          className="shrink-0 text-sm text-info underline underline-offset-2 hover:no-underline"
        >
          {t('common.viewAll')}
        </Link>
      )}
    </li>
  );
}

export default function PharmacyDashboard() {
  const { t } = useTranslation();
  const { user } = useAuth();

  const summary = useQuery({
    queryKey: ['pharmacy', 'summary'],
    queryFn: () => inventoryApi.summary(),
  });

  const flagged = useQuery({
    queryKey: ['inventory', { status: 'flagged' }],
    queryFn: () => inventoryApi.list({ status: 'flagged', limit: 10 }),
  });

  const unverified = useQuery({
    queryKey: ['inventory', { status: 'unverified' }],
    queryFn: () => inventoryApi.list({ status: 'unverified', limit: 5 }),
  });

  const relevant = useQuery({
    queryKey: ['pharmacy', 'relevant-alerts'],
    queryFn: () => inventoryApi.relevantAlerts(5),
  });

  const flaggedRows = flagged.data?.results ?? [];
  const unverifiedRows = unverified.data?.results ?? [];
  const reviewCoverage = summary.data
    ? Math.round(
        ((summary.data.totalItems - summary.data.unverified) /
          Math.max(summary.data.totalItems, 1)) *
          100,
      )
    : 0;

  return (
    <div className="min-h-screen bg-slate-50/70">
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-info">
              Operations
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-brand-900">
              {t('pharmacy.title')}
            </h1>
            <p className="mt-1 text-sm text-slate-600">{user?.pharmacy?.name ?? user?.name}</p>
          </div>
          {summary.data && (
            <span className="inline-flex items-center gap-2 rounded-full border border-brand-200 bg-brand-50/80 px-3 py-1.5 text-xs font-semibold text-brand-800">
              <span className="size-2 animate-pulse rounded-full bg-brand-500" />
              CDSCO Registry Live
              <span className="font-normal text-brand-700">
                · Updated {formatDate(summary.data.registryUpdatedAt)}
              </span>
            </span>
          )}
        </div>

        {/* Stat row */}
        <div className="mt-6 grid items-stretch gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile
            icon={Package}
            value={summary.data ? formatCount(summary.data.totalItems) : '—'}
            label={t('pharmacy.stats.items')}
          />
          <StatTile
            icon={AlertTriangle}
            tone={summary.data && summary.data.flagged > 0 ? 'alert' : 'neutral'}
            value={summary.data ? formatCount(summary.data.flagged) : '—'}
            label={t('pharmacy.stats.flagged')}
          />
          <StatTile
            icon={HelpCircle}
            tone="warning"
            value={summary.data ? formatCount(summary.data.unverified) : '—'}
            label={t('pharmacy.stats.unverified')}
          />
          <StatTile
            icon={ClipboardList}
            value={
              summary.data?.lastFullCheckAt
                ? formatDate(summary.data.lastFullCheckAt)
                : t('pharmacy.stats.never')
            }
            label={t('pharmacy.stats.lastCheck')}
          />
        </div>

        <div className="mt-6 grid items-stretch gap-5 lg:grid-cols-3">
          {/* Flagged stock — the reason this page exists, so it gets two thirds. */}
          <section className="h-full lg:col-span-2">
            <Card flush className="h-full rounded-2xl shadow-[0_10px_30px_rgba(15,23,42,0.05)]">
              <CardHeader>
                <div>
                  <CardTitle>{t('pharmacy.flagged.title')}</CardTitle>
                </div>
                <Link
                  to="/pharmacy/flagged"
                  className="shrink-0 text-sm text-info underline underline-offset-2 hover:no-underline"
                >
                  {t('pharmacy.flagged.viewAll')}
                </Link>
              </CardHeader>

              {flagged.isPending && (
                <ul className="divide-y divide-slate-100">
                  {[0, 1, 2].map((row) => (
                    <li key={row} className="p-4">
                      <span className="block h-4 w-1/2 animate-pulse rounded bg-slate-200" />
                    </li>
                  ))}
                </ul>
              )}

              {flagged.isError && (
                <p className="p-5 text-sm text-slate-600">{t('pharmacy.error')}</p>
              )}

              {flagged.data && flaggedRows.length === 0 && (
                <div className="p-6 sm:p-8">
                  <div className="flex items-start gap-4">
                    <div className="grid size-12 shrink-0 place-items-center rounded-2xl border border-brand-200 bg-brand-50 text-brand-700">
                      <ShieldCheck aria-hidden className="size-6" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-slate-800">
                        {t('pharmacy.flagged.empty')}
                      </p>
                      {/* Zero flagged items is NOT an all-clear. Same reasoning as
                    State B: absence of a published alert is not evidence of
                    quality (Invariant I2). */}
                      <p className="mt-2 max-w-prose text-sm leading-6 text-slate-600">
                        {t('pharmacy.flagged.emptyNote')}
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {flaggedRows.length > 0 && (
                <ul className="divide-y divide-slate-100">
                  {flaggedRows.map((item) => (
                    <FlaggedRow key={item.id} item={item} />
                  ))}
                </ul>
              )}
            </Card>
          </section>

          <div className="flex h-full flex-col gap-5">
            {/* Quick actions */}
            <Card className="rounded-2xl shadow-[0_10px_30px_rgba(15,23,42,0.05)]">
              <CardTitle>{t('pharmacy.actions.title')}</CardTitle>
              <div className="mt-4 grid grid-cols-2 gap-3">
                <Link to="/scan" className="h-full">
                  <ActionTile icon={Camera} label={t('pharmacy.actions.scan')} primary />
                </Link>
                <Link to="/pharmacy/bulk-check" className="h-full">
                  <ActionTile icon={FileSpreadsheet} label={t('pharmacy.actions.bulk')} />
                </Link>
                <Link to="/pharmacy/bill" className="h-full">
                  <ActionTile icon={Receipt} label={t('pharmacy.actions.bill')} />
                </Link>
                <Link to="/pharmacy/inventory" className="h-full">
                  <ActionTile icon={Package} label={t('pharmacy.actions.inventory')} />
                </Link>
              </div>
            </Card>

            <Card className="rounded-2xl border-sky-100 bg-sky-50/50 shadow-[0_10px_30px_rgba(15,23,42,0.05)]">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <CardTitle>Inventory review coverage</CardTitle>
                  <p className="mt-1 text-sm leading-6 text-slate-600">
                    Batches checked against the CDSCO registry.
                  </p>
                </div>
                <div
                  className="grid size-20 shrink-0 place-items-center rounded-full"
                  style={{ background: `conic-gradient(#0f766e ${reviewCoverage}%, #dbeafe 0)` }}
                >
                  <div className="grid size-14 place-items-center rounded-full bg-white text-sm font-bold text-brand-900">
                    {summary.data ? `${reviewCoverage}%` : '—'}
                  </div>
                </div>
              </div>
            </Card>

            {/* Unverified stock */}
            <Card flush className="rounded-2xl shadow-[0_10px_30px_rgba(15,23,42,0.05)]">
              <CardHeader>
                <CardTitle>{t('pharmacy.unverified.title')}</CardTitle>
              </CardHeader>
              <div className="p-5 pt-4">
                <p className="text-sm text-slate-600">{t('pharmacy.unverified.lead')}</p>
                {unverified.data && unverifiedRows.length === 0 ? (
                  <p className="mt-3 text-sm text-slate-600">{t('pharmacy.unverified.empty')}</p>
                ) : (
                  <>
                    <ul className="mt-3 space-y-1.5 text-sm text-slate-700">
                      {unverifiedRows.map((item) => (
                        <li key={item.id} className="truncate">
                          {item.drugName} · {item.batchNumber}
                        </li>
                      ))}
                    </ul>
                    <Link to="/pharmacy/bulk-check" className="mt-4 inline-block">
                      <Button variant="secondary" size="sm">
                        {t('pharmacy.unverified.cta')}
                      </Button>
                    </Link>
                  </>
                )}
              </div>
            </Card>
          </div>
        </div>

        {/* Alerts filtered to manufacturers actually stocked — without that filter
          this is just the public feed. */}
        <Card flush className="mt-5 rounded-2xl shadow-[0_10px_30px_rgba(15,23,42,0.05)]">
          <CardHeader>
            <div>
              <CardTitle>{t('pharmacy.relevant.title')}</CardTitle>
            </div>
          </CardHeader>

          {relevant.data && relevant.data.length === 0 && (
            <div className="flex items-center gap-4 p-6 sm:p-8">
              <div className="grid size-12 shrink-0 place-items-center rounded-2xl border border-sky-200 bg-sky-50 text-sky-700">
                <CheckCircle2 aria-hidden className="size-6" />
              </div>
              <p className="text-sm leading-6 text-slate-600">{t('pharmacy.relevant.empty')}</p>
            </div>
          )}

          {relevant.data && relevant.data.length > 0 && (
            <ul className="divide-y divide-slate-100">
              {relevant.data.map((record) => (
                <li key={record.id}>
                  <Link
                    to={`/batch/${record.id}`}
                    className="flex flex-wrap items-baseline justify-between gap-2 p-4 transition hover:bg-slate-50"
                  >
                    <span className="font-medium text-brand-900">{record.drugName}</span>
                    <span className="text-sm text-slate-600">
                      {record.manufacturer} · {record.nsqReason}
                    </span>
                    <span className="text-sm text-slate-500">
                      {formatDate(record.alertPublishedAt)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

function ActionTile({
  icon: Icon,
  label,
  primary = false,
}: {
  icon: typeof Camera;
  label: string;
  primary?: boolean;
}) {
  return (
    <div
      className={`group flex min-h-24 flex-col justify-between rounded-xl border p-3 transition hover:-translate-y-0.5 hover:shadow-md ${
        primary
          ? 'border-brand-800 bg-gradient-to-br from-brand-900 to-brand-800 text-white'
          : 'border-slate-200 bg-white text-slate-700 hover:border-sky-200'
      }`}
    >
      <Icon aria-hidden className={`size-5 ${primary ? 'text-brand-200' : 'text-sky-700'}`} />
      <span className="flex items-center justify-between gap-1 text-sm font-medium">
        {label}
        <ArrowRight
          aria-hidden
          className="size-3.5 transition-transform group-hover:translate-x-0.5"
        />
      </span>
    </div>
  );
}
