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
  Camera,
  ClipboardList,
  FileSpreadsheet,
  HelpCircle,
  Package,
  Receipt,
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
  tone?: 'neutral' | 'alert';
  icon: typeof Package;
}) {
  return (
    <Card
      className={
        tone === 'alert' ? 'border-verdict-recalled-border bg-verdict-recalled-bg' : undefined
      }
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-2xl font-semibold tabular-nums tracking-tight text-brand-900">
            {value}
          </p>
          <p className="mt-1 text-sm text-slate-600">{label}</p>
        </div>
        <Icon
          aria-hidden
          className={`size-5 shrink-0 ${tone === 'alert' ? 'text-verdict-recalled' : 'text-slate-400'}`}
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

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-brand-900">{t('pharmacy.title')}</h1>
          <p className="mt-1 text-sm text-slate-600">{user?.pharmacy?.name ?? user?.name}</p>
        </div>
        {summary.data && (
          <p className="text-xs text-slate-500">
            {t('pharmacy.registry', { date: formatDate(summary.data.registryUpdatedAt) })}
          </p>
        )}
      </div>

      {/* Stat row */}
      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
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

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        {/* Flagged stock — the reason this page exists, so it gets two thirds. */}
        <section className="lg:col-span-2">
          <Card flush>
            <CardHeader>
              <div>
                <CardTitle>{t('pharmacy.flagged.title')}</CardTitle>
                <p className="mt-1 text-sm text-slate-600">{t('pharmacy.flagged.lead')}</p>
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

            {flagged.isError && <p className="p-5 text-sm text-slate-600">{t('pharmacy.error')}</p>}

            {flagged.data && flaggedRows.length === 0 && (
              <div className="p-5">
                <p className="text-sm font-medium text-slate-800">{t('pharmacy.flagged.empty')}</p>
                {/* Zero flagged items is NOT an all-clear. Same reasoning as
                    State B: absence of a published alert is not evidence of
                    quality (Invariant I2). */}
                <p className="mt-2 max-w-prose text-sm text-slate-600">
                  {t('pharmacy.flagged.emptyNote')}
                </p>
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

        <div className="space-y-4">
          {/* Quick actions */}
          <Card>
            <CardTitle>{t('pharmacy.actions.title')}</CardTitle>
            <div className="mt-4 flex flex-col gap-2">
              <Link to="/scan">
                <Button className="w-full justify-start">
                  <Camera aria-hidden className="size-4" />
                  {t('pharmacy.actions.scan')}
                </Button>
              </Link>
              <Link to="/pharmacy/bulk-check">
                <Button variant="secondary" className="w-full justify-start">
                  <FileSpreadsheet aria-hidden className="size-4" />
                  {t('pharmacy.actions.bulk')}
                </Button>
              </Link>
              <Link to="/pharmacy/bill">
                <Button variant="secondary" className="w-full justify-start">
                  <Receipt aria-hidden className="size-4" />
                  {t('pharmacy.actions.bill')}
                </Button>
              </Link>
              <Link to="/pharmacy/inventory">
                <Button variant="secondary" className="w-full justify-start">
                  <Package aria-hidden className="size-4" />
                  {t('pharmacy.actions.inventory')}
                </Button>
              </Link>
            </div>
          </Card>

          {/* Unverified stock */}
          <Card flush>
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
      <Card flush className="mt-4">
        <CardHeader>
          <div>
            <CardTitle>{t('pharmacy.relevant.title')}</CardTitle>
            <p className="mt-1 text-sm text-slate-600">{t('pharmacy.relevant.lead')}</p>
          </div>
        </CardHeader>

        {relevant.data && relevant.data.length === 0 && (
          <p className="p-5 text-sm text-slate-600">{t('pharmacy.relevant.empty')}</p>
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
  );
}
