// P19 — /admin/registry — Registry Management
// See docs/AushadhCheck_Work_Breakdown.md §8 for full spec.
//
// READ SIDE ONLY, and deliberately so.
//
// Browsing runs against the real registry via GET /batches/search. Editing does
// not exist yet: creating, amending or soft-deleting a record changes what this
// app tells a pharmacist a government document said, so it needs endpoints that
// write an immutable audit record (§3.11) and preserve traceability to the
// source (Invariant I7). Those endpoints are not built.
//
// The previous version of this page had working-looking Delete and "Add record"
// buttons that only mutated local state. An admin could click Delete, watch the
// row disappear, and believe a registry record was gone while it was untouched
// on the server. A control that lies about what it did is worse than no control,
// so both are stated as unavailable rather than faked.
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Download, Info } from 'lucide-react';
import * as registryApi from '../../../api/registry';
import type { BatchRecord } from '../../../api/types';
import { Button } from '../../../components/ui/Button';
import { Card } from '../../../components/ui/Card';
import { useOffline } from '../../../contexts/OfflineContext';
import { formatCount, formatDate } from '../../../lib/format';

const PAGE_SIZE = 20;

/** Export what is on screen, from data already loaded — no extra endpoint. */
function toCsv(rows: BatchRecord[]): string {
  const escape = (value: string) => `"${value.replace(/"/g, '""')}"`;
  const header = [
    'batch_number',
    'drug_name',
    'manufacturer',
    'nsq_reason',
    'testing_lab',
    'published_at',
    'source_checksum',
  ];
  const body = rows.map((r) =>
    [
      r.batchNumber,
      r.drugName,
      r.manufacturer,
      r.nsqReason,
      r.testingLab ?? '',
      r.alertPublishedAt,
      r.source.checksum ?? '',
    ]
      .map(escape)
      .join(','),
  );
  return [header.join(','), ...body].join('\n');
}

export default function Registry() {
  const { t } = useTranslation();
  const { isOnline } = useOffline();
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const q = params.get('q') ?? '';
  const page = Math.max(1, Number(params.get('page') ?? 1));
  const [draft, setDraft] = useState(q);

  const records = useQuery({
    queryKey: ['registry', 'admin', { q, page }],
    queryFn: () => registryApi.search({ ...(q ? { q } : {}), page, limit: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });

  const rows = useMemo(() => records.data?.results ?? [], [records.data]);
  const total = records.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const update = (next: Record<string, string | null>) => {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value === null || value === '') merged.delete(key);
      else merged.set(key, value);
    }
    setParams(merged);
    setSelected(new Set());
  };

  const toggle = (id: string) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const exportSelected = () => {
    const chosen = rows.filter((r) => selected.has(r.id));
    const blob = new Blob([toCsv(chosen)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `aushadhcheck-registry-${new Date().toISOString().slice(0, 10)}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">Registry management</h1>
      <p className="mt-2 max-w-prose text-sm text-slate-600">
        Every published CDSCO record the app holds. Each row links to its full provenance.
      </p>

      {/* Editing is absent, and says so. Better an explained gap than a button
          that appears to work. */}
      <Card className="mt-4">
        <p className="flex items-start gap-2 text-sm text-slate-600">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-brand-900" />
          <span>
            This view is read-only. Adding, amending or removing a record changes what the app
            reports a government document said, so it requires endpoints that record who changed
            what and keep the link to the source intact. Those are not built yet.
          </span>
        </p>
      </Card>

      <Card className="mt-4">
        <form
          className="flex flex-col gap-3 sm:flex-row sm:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            update({ q: draft.trim(), page: null });
          }}
        >
          <label className="flex-1">
            <span className="text-sm font-medium text-slate-800">
              Search batch, medicine or manufacturer
            </span>
            <input
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
              }}
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
            />
          </label>
          <Button type="submit">Search</Button>
          <Button
            type="button"
            variant="secondary"
            disabled={selected.size === 0}
            onClick={exportSelected}
          >
            <Download aria-hidden className="size-4" />
            Export selected ({selected.size})
          </Button>
        </form>
      </Card>

      {!isOnline && (
        <Card className="mt-4">
          <p className="text-sm text-slate-600">
            You are offline, so the registry cannot be loaded right now.
          </p>
        </Card>
      )}

      {isOnline && records.isError && (
        <Card className="mt-4">
          <p className="text-sm text-slate-600">Could not load the registry.</p>
          <Button
            variant="secondary"
            className="mt-4"
            onClick={() => {
              void records.refetch();
            }}
          >
            {t('common.retry')}
          </Button>
        </Card>
      )}

      {records.isPending && isOnline && (
        <div className="mt-4 space-y-2" role="status" aria-busy="true">
          {[0, 1, 2, 3, 4].map((row) => (
            <div key={row} className="h-12 animate-pulse rounded-lg bg-slate-100" />
          ))}
        </div>
      )}

      {records.data && rows.length === 0 && (
        <Card className="mt-4">
          <p className="text-sm text-slate-600">
            {q ? 'No records match that search.' : 'The registry is empty.'}
          </p>
        </Card>
      )}

      {rows.length > 0 && (
        <>
          <p className="mt-4 text-sm text-slate-600">
            {q
              ? `${formatCount(rows.length)} of ${formatCount(total)} matching records`
              : `${formatCount(total)} records`}
          </p>

          <div className="mt-2 overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-100 bg-slate-50 text-xs text-slate-500">
                <tr>
                  <th className="w-8 px-4 py-3" />
                  <th className="px-4 py-3 font-medium">Batch</th>
                  <th className="px-4 py-3 font-medium">Medicine</th>
                  <th className="px-4 py-3 font-medium">Manufacturer</th>
                  <th className="px-4 py-3 font-medium">Reason</th>
                  <th className="px-4 py-3 font-medium">Published</th>
                  <th className="px-4 py-3 font-medium">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((record) => (
                  <tr key={record.id}>
                    <td className="px-4 py-3">
                      <input
                        type="checkbox"
                        checked={selected.has(record.id)}
                        onChange={() => {
                          toggle(record.id);
                        }}
                        aria-label={`Select ${record.batchNumber}`}
                      />
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">
                      <Link
                        to={`/batch/${record.id}`}
                        className="text-info underline underline-offset-2 hover:no-underline"
                      >
                        {record.batchNumber}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{record.drugName}</td>
                    <td className="max-w-56 truncate px-4 py-3 text-slate-600">
                      {record.manufacturer}
                    </td>
                    <td className="max-w-56 truncate px-4 py-3 text-slate-600">
                      {record.nsqReason}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {formatDate(record.alertPublishedAt)}
                    </td>
                    <td className="px-4 py-3">
                      {/* Invariant I7. `extractionMethod` says how the row was
                          read, which is what an admin needs to judge it. */}
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                        {record.source.extractionMethod}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {pages > 1 && (
            <div className="mt-4 flex items-center justify-between">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => {
                  update({ page: String(page - 1) });
                }}
              >
                <ChevronLeft aria-hidden className="size-4" />
                Previous
              </Button>
              <span className="text-sm text-slate-600">
                Page {formatCount(page)} of {formatCount(pages)}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= pages}
                onClick={() => {
                  update({ page: String(page + 1) });
                }}
              >
                Next
                <ChevronRight aria-hidden className="size-4" />
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
