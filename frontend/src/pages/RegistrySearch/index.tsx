// P11 — Registry Search  ·  /registry
//
// Public, no auth. This page IS the argument: CDSCO publishes alerts as static
// PDFs, and this is the queryable interface they never provided. That is what
// "publication is not delivery" means in practice, so it has to be good.
//
// Note on framing: every row here is a published alert. Finding nothing is NOT
// a safety result — most batches in circulation have never been tested, so the
// empty state says so explicitly rather than reading as an all-clear (I2).
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Factory,
  FileText,
  ListFilter,
  Search,
  TestTube,
} from 'lucide-react';
import * as registryApi from '../../api/registry';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { formatCount, formatDate } from '../../lib/format';

const PAGE_SIZE = 20;

const selectClass =
  'mt-1 min-h-11 w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-8 text-sm text-slate-900 shadow-sm transition focus-visible:border-brand-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

const fieldIconClass =
  'pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400';

function findingTone(reason: string): 'recalled' | 'no_alert_on_record' {
  return /label|packaging|description/i.test(reason) ? 'no_alert_on_record' : 'recalled';
}

type Sort = 'published_desc' | 'published_asc';

export default function RegistrySearch() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();

  // The URL is the source of truth, so a search is shareable and the links from
  // P7 ("View all alerts from this manufacturer") land correctly.
  const query = params.get('q') ?? '';
  const manufacturer = params.get('manufacturer') ?? '';
  const reason = params.get('reason') ?? '';
  const lab = params.get('lab') ?? '';
  const from = params.get('from') ?? '';
  const to = params.get('to') ?? '';
  const sort: Sort = params.get('sort') === 'published_asc' ? 'published_asc' : 'published_desc';
  const page = Math.max(1, Number(params.get('page') ?? 1));

  // The input is a draft; it resyncs when the URL query changes underneath it —
  // arriving from a P7 link, or clearing filters. Adjusting state during render
  // is the supported pattern for this; an effect would cascade a second render.
  const [draft, setDraft] = useState(query);
  const [lastQuery, setLastQuery] = useState(query);
  if (query !== lastQuery) {
    setLastQuery(query);
    setDraft(query);
  }

  const update = (next: Record<string, string | null>) => {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value === null || value === '') merged.delete(key);
      else merged.set(key, value);
    }
    // Any change other than paging returns to the first page.
    if (!('page' in next)) merged.delete('page');
    setParams(merged);
  };

  const { data, isPending, isError } = useQuery({
    queryKey: ['registry', 'search', { query, manufacturer, reason, lab, from, to, sort, page }],
    queryFn: () =>
      registryApi.search({
        ...(query ? { q: query } : {}),
        ...(manufacturer ? { manufacturer } : {}),
        ...(reason ? { reason } : {}),
        ...(lab ? { lab } : {}),
        ...(from ? { from } : {}),
        ...(to ? { to } : {}),
        sort,
        page,
        limit: PAGE_SIZE,
      }),
    // Keeps the table on screen while the next page loads, instead of flashing
    // skeletons on every keystroke-driven refetch.
    placeholderData: keepPreviousData,
  });

  // Options come from the registry itself, so a filter can never offer a value
  // that matches nothing.
  const { data: facets } = useQuery({
    queryKey: ['registry', 'facets'],
    queryFn: () => registryApi.facets(),
    staleTime: Infinity,
  });

  const pages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const activeFilters = [manufacturer, reason, lab, from, to].filter(Boolean).length;
  const filtered = Boolean(query) || activeFilters > 0;

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
        <header className="relative overflow-hidden rounded-2xl border border-slate-200 bg-brand-50 px-5 py-6 shadow-[0_4px_20px_rgba(0,0,0,0.05)] sm:px-7">
          <div className="relative z-10">
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.12em] text-info">
              CDSCO alert registry
            </p>
            <h1 className="text-xl font-semibold text-brand-900">{t('registry.title')}</h1>
            <p className="mt-2 max-w-prose text-sm text-slate-600">{t('registry.lead')}</p>
          </div>
          <div aria-hidden className="absolute -right-3 -top-6 text-brand-900/[0.06]">
            <FileText className="size-36" strokeWidth={1} />
            <Search className="absolute bottom-1 right-0 size-20" strokeWidth={1.5} />
          </div>
        </header>

        <Card className="mt-6 border-slate-200 shadow-[0_4px_20px_rgba(0,0,0,0.05)]">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              update({ q: draft.trim() });
            }}
          >
            <label className="block">
              <span className="text-sm font-medium text-slate-800">{t('registry.queryLabel')}</span>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                <div className="relative w-full">
                  <Search aria-hidden className={fieldIconClass} />
                  <input
                    value={draft}
                    onChange={(event) => {
                      setDraft(event.target.value);
                    }}
                    placeholder={t('registry.queryPlaceholder')}
                    autoCorrect="off"
                    spellCheck={false}
                    className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pl-9 pr-3 text-base text-slate-900 shadow-sm transition focus-visible:border-brand-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
                  />
                </div>
                <Button type="submit" size="md" className="shrink-0">
                  <Search aria-hidden className="size-3" />
                  {t('registry.submit')}
                </Button>
              </div>
            </label>
          </form>

          <div className="mt-5 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2 lg:grid-cols-3">
            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">
                {t('registry.filters.manufacturer')}
              </span>
              <div className="relative">
                <Factory aria-hidden className={fieldIconClass} />
                <select
                  value={manufacturer}
                  onChange={(event) => {
                    update({ manufacturer: event.target.value });
                  }}
                  className={selectClass}
                >
                  <option value="">{t('registry.filters.allManufacturers')}</option>
                  {(facets?.manufacturers ?? []).map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </div>
            </label>

            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">
                {t('registry.filters.reason')}
              </span>
              <div className="relative">
                <TestTube aria-hidden className={fieldIconClass} />
                <select
                  value={reason}
                  onChange={(event) => {
                    update({ reason: event.target.value });
                  }}
                  className={selectClass}
                >
                  <option value="">{t('registry.filters.allReasons')}</option>
                  {(facets?.reasons ?? []).map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </div>
            </label>

            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">{t('registry.filters.lab')}</span>
              <div className="relative">
                <ListFilter aria-hidden className={fieldIconClass} />
                <select
                  value={lab}
                  onChange={(event) => {
                    update({ lab: event.target.value });
                  }}
                  className={selectClass}
                >
                  <option value="">{t('registry.filters.allLabs')}</option>
                  {(facets?.labs ?? []).map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </div>
            </label>

            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">{t('registry.filters.from')}</span>
              <input
                type="date"
                value={from}
                onChange={(event) => {
                  update({ from: event.target.value });
                }}
                className={selectClass}
              />
            </label>

            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">{t('registry.filters.to')}</span>
              <input
                type="date"
                value={to}
                onChange={(event) => {
                  update({ to: event.target.value });
                }}
                className={selectClass}
              />
            </label>

            <label className="text-sm text-slate-700">
              <span className="block font-medium text-slate-800">{t('registry.sort.label')}</span>
              <select
                value={sort}
                onChange={(event) => {
                  update({ sort: event.target.value });
                }}
                className={selectClass}
              >
                <option value="published_desc">{t('registry.sort.newest')}</option>
                <option value="published_asc">{t('registry.sort.oldest')}</option>
              </select>
            </label>
          </div>

          {filtered && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              {activeFilters > 0 && (
                <Badge tone="info">
                  {t('registry.filters.filtersApplied', { count: activeFilters })}
                </Badge>
              )}
              <button
                type="button"
                onClick={() => {
                  setParams(new URLSearchParams());
                }}
                className="text-sm text-info underline underline-offset-2 hover:no-underline"
              >
                {t('registry.filters.clear')}
              </button>
            </div>
          )}
        </Card>

        {isPending && (
          <div className="mt-6 space-y-2" role="status">
            {[0, 1, 2, 3, 4].map((row) => (
              <div key={row} className="h-14 animate-pulse rounded-lg bg-slate-100" />
            ))}
          </div>
        )}

        {isError && (
          <Card className="mt-6">
            <p className="text-sm text-slate-600">{t('common.unreachable')}</p>
          </Card>
        )}

        {data && (
          <>
            <p className="mt-6 text-sm text-slate-600">
              {query
                ? t('registry.resultsFor', { count: formatCount(data.total), query })
                : t('registry.resultsAll', { count: formatCount(data.total) })}
            </p>

            {data.results.length === 0 ? (
              <Card className="mt-3 border-verdict-no-alert-border bg-verdict-no-alert-bg">
                <h2 className="font-semibold text-brand-900">{t('registry.empty.title')}</h2>
                {/* Absence of a record is not evidence of safety (I2). */}
                <p className="mt-2 max-w-prose text-sm text-slate-700">
                  {t('registry.empty.body')}
                </p>
                <Link to="/scan" className="mt-4 inline-block">
                  <Button variant="secondary">{t('registry.empty.cta')}</Button>
                </Link>
              </Card>
            ) : (
              <>
                <Card
                  flush
                  className="mt-3 overflow-x-auto border-slate-200 shadow-[0_4px_20px_rgba(0,0,0,0.05)]"
                >
                  <table className="w-full min-w-[52rem] text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 bg-brand-50 text-left text-slate-500">
                        <th scope="col" className="px-4 py-3 font-bold">
                          {t('registry.columns.drug')}
                        </th>
                        <th scope="col" className="px-4 py-3 font-bold">
                          {t('registry.columns.batch')}
                        </th>
                        <th scope="col" className="px-4 py-3 font-bold">
                          {t('registry.columns.manufacturer')}
                        </th>
                        <th scope="col" className="px-4 py-3 font-bold">
                          {t('registry.columns.reason')}
                        </th>
                        <th scope="col" className="px-4 py-3 font-bold">
                          {t('registry.columns.published')}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.results.map((record) => (
                        <tr key={record.id} className="transition hover:bg-slate-50">
                          <td className="px-4 py-3">
                            <Link
                              to={`/batch/${record.id}`}
                              className="font-medium text-brand-900 underline-offset-2 hover:underline"
                            >
                              {record.drugName}
                            </Link>
                          </td>
                          <td className="px-4 py-3 tabular-nums text-slate-700">
                            {record.batchNumber}
                          </td>
                          <td className="px-4 py-3 text-slate-700">{record.manufacturer}</td>
                          <td className="px-4 py-3">
                            <Badge tone={findingTone(record.nsqReason)}>
                              <AlertTriangle aria-hidden className="mr-1 size-3.5" />
                              {record.nsqReason}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap text-slate-600">
                            {formatDate(record.alertPublishedAt)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </Card>

                <p className="mt-3 text-xs text-slate-500">{t('registry.note')}</p>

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
          </>
        )}
      </div>
    </div>
  );
}
