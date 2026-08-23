// P15 — Flagged Stock  ·  /pharmacy/flagged
//
// Two jobs: let a pharmacist record what they did about each flagged batch, and
// produce something they can put in a folder. Pharmacies keep paper records for
// inspection, so the print view is a requirement rather than a nicety — hence
// the `print:` variants that strip the chrome and controls, and the header that
// only appears on paper.
//
// Every entry cites its source document and page (Invariant I7), because a
// printout that asserts a finding without a citation is worth little to an
// inspector.
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, ExternalLink, Printer } from 'lucide-react';
import * as inventoryApi from '../../../api/inventory';
import * as registryApi from '../../../api/registry';
import type { InventoryAction, InventoryItem } from '../../../api/types';
import { Button } from '../../../components/ui/Button';
import { Card, CardTitle } from '../../../components/ui/Card';
import { downloadCsv, toCsv } from '../../../lib/csv';
import { formatCount, formatDate } from '../../../lib/format';

const ACTIONS: InventoryAction[] = ['none', 'quarantined', 'returned', 'disposed'];

function FlaggedCard({ item }: { item: InventoryItem }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  // The registry record behind the flag, fetched so the printout can cite the
  // source document and page rather than just naming a finding.
  const record = useQuery({
    queryKey: ['batch', item.batchId],
    queryFn: () => registryApi.get(item.batchId ?? ''),
    enabled: Boolean(item.batchId),
  });

  const setAction = useMutation({
    mutationFn: (action: InventoryAction) => inventoryApi.updateAction(item.id, action),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });

  return (
    <Card className="break-inside-avoid border-verdict-recalled-border print:border print:border-slate-300 print:bg-white">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <CardTitle>{item.drugName}</CardTitle>
        <span className="text-sm tabular-nums text-slate-600">{item.batchNumber}</span>
      </div>

      <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-slate-500">{t('inventory.columns.manufacturer')}</dt>
          <dd className="font-medium text-slate-900">{item.manufacturer}</dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('flaggedPage.quantity')}</dt>
          <dd className="font-medium tabular-nums text-slate-900">{formatCount(item.quantity)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('flaggedPage.reason')}</dt>
          <dd className="font-medium text-verdict-recalled print:text-slate-900">
            {item.nsqReason ?? '—'}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('flaggedPage.flaggedOn')}</dt>
          <dd className="font-medium text-slate-900">
            {item.lastCheckedAt ? formatDate(item.lastCheckedAt) : '—'}
          </dd>
        </div>
      </dl>

      {/* I7: the citation is what makes this printout usable as evidence. An
          inspector reading a dead link is worse served than one reading an
          honest note about where the record came from. */}
      {record.data && (
        <p className="mt-3 text-sm">
          <span className="text-slate-500">{t('flaggedPage.source')}: </span>
          {record.data.source.pdfUrl ? (
            <a
              href={record.data.source.pdfUrl}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1 text-info underline underline-offset-2 print:text-slate-900 print:no-underline"
            >
              <ExternalLink aria-hidden className="size-3.5 print:hidden" />
              {record.data.source.pageNumber !== null
                ? t('result.common.viewSource', { page: record.data.source.pageNumber })
                : t('result.common.viewSourceNoPage')}
            </a>
          ) : (
            <span className="text-slate-700">{t('result.common.sourceUnavailable')}</span>
          )}
        </p>
      )}

      <div className="mt-4 border-t border-slate-100 pt-3">
        <p className="text-sm text-slate-500">{t('flaggedPage.actionLabel')}</p>

        {/* Interactive on screen… */}
        <div className="mt-2 flex flex-wrap gap-2 print:hidden">
          {ACTIONS.map((action) => (
            <button
              key={action}
              type="button"
              disabled={setAction.isPending}
              onClick={() => {
                setAction.mutate(action);
              }}
              className={
                item.action === action
                  ? 'rounded-full bg-brand-900 px-3 py-1.5 text-sm font-medium text-white'
                  : 'rounded-full bg-slate-100 px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-200'
              }
            >
              {t(`flaggedPage.actions.${action}`)}
            </button>
          ))}
        </div>

        {/* …and a plain statement on paper, plus a blank line to sign. */}
        <p className="mt-2 hidden text-sm font-medium text-slate-900 print:block">
          {t(`flaggedPage.actions.${item.action}`)}
        </p>
      </div>
    </Card>
  );
}

export default function Flagged() {
  const { t } = useTranslation();

  const flagged = useQuery({
    queryKey: ['inventory', { status: 'flagged' }],
    queryFn: () => inventoryApi.list({ status: 'flagged', limit: 100 }),
  });

  const rows = flagged.data?.results ?? [];

  return (
    <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6 lg:py-8 print:max-w-none print:px-0 print:py-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-brand-900">{t('flaggedPage.title')}</h1>
          <p className="mt-1 max-w-prose text-sm text-slate-600 print:hidden">
            {t('flaggedPage.lead')}
          </p>
        </div>

        <div className="flex flex-wrap gap-2 print:hidden">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              window.print();
            }}
          >
            <Printer aria-hidden className="size-4" />
            {t('flaggedPage.print')}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              downloadCsv(
                `flagged-stock-${new Date().toISOString().slice(0, 10)}.csv`,
                toCsv(
                  [
                    'medicine',
                    'batch_number',
                    'manufacturer',
                    'quantity',
                    'finding',
                    'flagged_on',
                    'action',
                  ],
                  rows.map((item) => [
                    item.drugName,
                    item.batchNumber,
                    item.manufacturer,
                    item.quantity,
                    item.nsqReason,
                    item.lastCheckedAt,
                    item.action,
                  ]),
                ),
              );
            }}
          >
            <Download aria-hidden className="size-4" />
            {t('flaggedPage.export')}
          </Button>
        </div>
      </div>

      {/* Print-only header: a sheet in a folder needs to say what it is. */}
      <div className="hidden print:mb-4 print:block">
        <p className="text-xs text-slate-600">
          {t('flaggedPage.printedOn', { date: formatDate(new Date().toISOString()) })}
        </p>
        <p className="mt-1 max-w-prose text-xs text-slate-600">{t('flaggedPage.printNote')}</p>
      </div>

      {flagged.isPending && (
        <div className="mt-6 space-y-3" role="status">
          {[0, 1].map((row) => (
            <div key={row} className="h-40 animate-pulse rounded-xl bg-slate-100" />
          ))}
        </div>
      )}

      {flagged.isError && (
        <Card className="mt-6">
          <p className="text-sm text-slate-600">{t('common.errorBody')}</p>
          <Button
            variant="secondary"
            className="mt-4"
            onClick={() => {
              void flagged.refetch();
            }}
          >
            {t('common.retry')}
          </Button>
        </Card>
      )}

      {flagged.data && rows.length === 0 && (
        <Card className="mt-6">
          <p className="text-sm font-medium text-slate-800">{t('flaggedPage.empty')}</p>
          {/* Zero flagged is not a pass — same reasoning as State B (I2). */}
          <p className="mt-2 max-w-prose text-sm text-slate-600">{t('flaggedPage.emptyNote')}</p>
          <Link to="/pharmacy/inventory" className="mt-4 inline-block">
            <Button variant="secondary">{t('pharmacy.actions.inventory')}</Button>
          </Link>
        </Card>
      )}

      {rows.length > 0 && (
        <div className="mt-6 space-y-3">
          {rows.map((item) => (
            <FlaggedCard key={item.id} item={item} />
          ))}
        </div>
      )}
    </div>
  );
}
