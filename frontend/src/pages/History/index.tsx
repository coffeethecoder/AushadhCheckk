// P8 — Scan History  ·  /history
//
// The spec asks for one thing here that is easy to treat as decoration and
// isn't: a visible note that these scans stay monitored against future alerts.
// It is what makes the backward channel legible instead of invisible, so it
// appears at the top and again next to the delete action — because deleting a
// scan silently opts you out of being warned later.
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BellRing, ChevronLeft, ChevronRight, Download, Trash2 } from 'lucide-react';
import * as scanApi from '../../api/scan';
import type { ScanHistoryItem, Verdict } from '../../api/types';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { formatCount, formatDate } from '../../lib/format';

const PAGE_SIZE = 20;

const VERDICTS: Verdict[] = ['recalled', 'no_alert_on_record', 'not_in_registry'];

/** Build a CSV client-side from rows already on screen — no extra endpoint. */
function toCsv(rows: ScanHistoryItem[]): string {
  const escape = (value: string) => `"${value.replace(/"/g, '""')}"`;
  const header = ['batch_number', 'medicine', 'manufacturer', 'result', 'checked_at'];
  const lines = rows.map((row) =>
    [row.batchNumber, row.drugName ?? '', row.manufacturer ?? '', row.verdict, row.verifiedAt]
      .map(escape)
      .join(','),
  );
  return [header.join(','), ...lines].join('\n');
}

export default function History() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const q = params.get('q') ?? '';
  const verdict = params.get('verdict') ?? '';
  const from = params.get('from') ?? '';
  const to = params.get('to') ?? '';
  const page = Math.max(1, Number(params.get('page') ?? 1));

  const [draft, setDraft] = useState(q);
  const [lastQ, setLastQ] = useState(q);
  if (q !== lastQ) {
    setLastQ(q);
    setDraft(q);
  }

  const update = (next: Record<string, string | null>) => {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value === null || value === '') merged.delete(key);
      else merged.set(key, value);
    }
    if (!('page' in next)) merged.delete('page');
    setParams(merged);
    setSelected(new Set());
  };

  const history = useQuery({
    queryKey: ['scan', 'history', { q, verdict, from, to, page }],
    queryFn: () =>
      scanApi.history({
        ...(q ? { q } : {}),
        ...(verdict ? { verdict: verdict as Verdict } : {}),
        ...(from ? { from } : {}),
        ...(to ? { to } : {}),
        page,
        limit: PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  });

  const remove = useMutation({
    mutationFn: async (ids: string[]) => {
      // Sequential rather than parallel: a burst of deletes against a
      // rate-limited endpoint is a self-inflicted 429.
      for (const id of ids) await scanApi.remove(id);
    },
    onSuccess: async () => {
      setSelected(new Set());
      await queryClient.invalidateQueries({ queryKey: ['scan'] });
    },
  });

  const rows = history.data?.results ?? [];
  const total = history.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = Boolean(q || verdict || from || to);

  const toggle = (id: string) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const exportCsv = () => {
    const blob = new Blob([toCsv(rows)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `aushadhcheck-scans-${new Date().toISOString().slice(0, 10)}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  const field =
    'rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('history.title')}</h1>
      {/* The backward channel, stated where the user can see it (P8). */}
      <p className="mt-2 flex max-w-prose items-start gap-2 text-sm text-slate-600">
        <BellRing aria-hidden className="mt-0.5 size-4 shrink-0 text-brand-900" />
        {t('history.lead')}
      </p>

      <Card className="mt-6">
        <form
          className="flex flex-col gap-3 sm:flex-row sm:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            update({ q: draft.trim() });
          }}
        >
          <label className="flex-1">
            <span className="text-sm font-medium text-slate-800">{t('history.search')}</span>
            <input
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
              }}
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
              className={`mt-1 w-full ${field}`}
            />
          </label>
          <Button type="submit">{t('registry.submit')}</Button>
        </form>

        <div className="mt-4 flex flex-wrap items-end gap-3">
          <label className="text-sm text-slate-700">
            <span className="block font-medium text-slate-800">{t('history.filterVerdict')}</span>
            <select
              value={verdict}
              onChange={(event) => {
                update({ verdict: event.target.value });
              }}
              className={`mt-1 ${field}`}
            >
              <option value="">{t('history.allVerdicts')}</option>
              {VERDICTS.map((value) => (
                <option key={value} value={value}>
                  {t(`verdict.${value}`)}
                </option>
              ))}
            </select>
          </label>

          <label className="text-sm text-slate-700">
            <span className="block font-medium text-slate-800">{t('history.from')}</span>
            <input
              type="date"
              value={from}
              onChange={(event) => {
                update({ from: event.target.value });
              }}
              className={`mt-1 ${field}`}
            />
          </label>

          <label className="text-sm text-slate-700">
            <span className="block font-medium text-slate-800">{t('history.to')}</span>
            <input
              type="date"
              value={to}
              onChange={(event) => {
                update({ to: event.target.value });
              }}
              className={`mt-1 ${field}`}
            />
          </label>

          {filtered && (
            <button
              type="button"
              onClick={() => {
                setParams(new URLSearchParams());
                setSelected(new Set());
              }}
              className="pb-2 text-sm text-info underline underline-offset-2 hover:no-underline"
            >
              {t('history.clear')}
            </button>
          )}
        </div>
      </Card>

      {history.isError && (
        <Card className="mt-6">
          <p className="text-sm text-slate-600">{t('history.error')}</p>
        </Card>
      )}

      {history.isPending && (
        <div className="mt-6 space-y-2" role="status">
          {[0, 1, 2, 3].map((row) => (
            <div key={row} className="h-14 animate-pulse rounded-lg bg-slate-100" />
          ))}
        </div>
      )}

      {history.data && rows.length === 0 && (
        <Card className="mt-6">
          {filtered ? (
            <>
              <h2 className="font-semibold text-brand-900">{t('history.emptyFiltered.title')}</h2>
              <Button
                variant="secondary"
                className="mt-4"
                onClick={() => {
                  setParams(new URLSearchParams());
                }}
              >
                {t('history.emptyFiltered.cta')}
              </Button>
            </>
          ) : (
            <>
              <h2 className="font-semibold text-brand-900">{t('history.empty.title')}</h2>
              <p className="mt-2 max-w-prose text-sm text-slate-600">{t('history.empty.body')}</p>
              <Link to="/scan" className="mt-4 inline-block">
                <Button>{t('history.empty.cta')}</Button>
              </Link>
            </>
          )}
        </Card>
      )}

      {history.data && rows.length > 0 && (
        <>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-600">
              {selected.size > 0
                ? t('history.selected', { count: selected.size })
                : filtered
                  ? t('history.countFiltered', {
                      count: formatCount(rows.length),
                      total: formatCount(total),
                    })
                  : t('history.count', { count: formatCount(total) })}
            </p>

            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" onClick={exportCsv}>
                <Download aria-hidden className="size-4" />
                {t('history.export')}
              </Button>

              {selected.size > 0 && (
                <Button
                  variant="danger"
                  size="sm"
                  disabled={remove.isPending}
                  onClick={() => {
                    // Destructive AND it silently ends monitoring, so the
                    // confirmation says so rather than just "are you sure".
                    if (!window.confirm(t('history.deleteConfirm', { count: selected.size })))
                      return;
                    remove.mutate([...selected]);
                  }}
                >
                  <Trash2 aria-hidden className="size-4" />
                  {remove.isPending ? t('history.deleting') : t('history.delete')}
                </Button>
              )}
            </div>
          </div>

          <Card flush className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th scope="col" className="w-10 px-4 py-3">
                    <input
                      type="checkbox"
                      aria-label={t('history.selectAll')}
                      checked={selected.size === rows.length && rows.length > 0}
                      onChange={(event) => {
                        setSelected(
                          event.target.checked ? new Set(rows.map((row) => row.id)) : new Set(),
                        );
                      }}
                      className="size-4"
                    />
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    {t('history.columns.medicine')}
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    {t('history.columns.batch')}
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    {t('history.columns.date')}
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    {t('history.columns.result')}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((row) => (
                  <tr key={row.id} className="transition hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <input
                        type="checkbox"
                        aria-label={row.batchNumber}
                        checked={selected.has(row.id)}
                        onChange={() => {
                          toggle(row.id);
                        }}
                        className="size-4"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <Link
                        to={`/scan/result/${row.id}`}
                        className="font-medium text-brand-900 underline-offset-2 hover:underline"
                      >
                        {row.drugName ?? row.batchNumber}
                      </Link>
                    </td>
                    <td className="px-4 py-3 tabular-nums text-slate-700">{row.batchNumber}</td>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-600">
                      {formatDate(row.verifiedAt)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={row.verdict}>{t(`verdict.${row.verdict}`)}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          <p className="mt-3 text-xs text-slate-500">{t('history.monitoringNote')}</p>

          {pages > 1 && (
            <div className="mt-4 flex items-center justify-between gap-3">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => {
                  update({ page: String(page - 1) });
                }}
              >
                <ChevronLeft aria-hidden className="size-4" />
                {t('registry.pagination.previous')}
              </Button>
              <span className="text-sm text-slate-600">
                {t('registry.pagination.page', { page, pages })}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= pages}
                onClick={() => {
                  update({ page: String(page + 1) });
                }}
              >
                {t('registry.pagination.next')}
                <ChevronRight aria-hidden className="size-4" />
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
