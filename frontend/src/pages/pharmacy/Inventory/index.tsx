// P13 — Inventory Management  ·  /pharmacy/inventory
//
// Desktop-first table with sortable columns, status filter chips, an inline add
// row, and bulk select → check / delete / export.
//
// "Check selected" re-runs the registry lookup. It can only ever move an item to
// `flagged` or `no_alert_on_record` — there is no third, reassuring state
// (Invariant I2), and `unverified` means we have not looked, which is a
// different fact from having looked and found nothing.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Download,
  Filter,
  Package,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react';
import * as inventoryApi from '../../../api/inventory';
import type { InventoryItem, InventoryStatus } from '../../../api/types';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card } from '../../../components/ui/Card';
import { cn } from '../../../lib/cn';
import { downloadCsv, toCsv } from '../../../lib/csv';
import { formatCount, formatDate } from '../../../lib/format';

const STATUSES: InventoryStatus[] = ['flagged', 'no_alert_on_record', 'unverified'];

type SortKey = 'drugName' | 'batchNumber' | 'manufacturer' | 'quantity' | 'lastCheckedAt';

/** Inventory status maps onto the verdict palette so colour means one thing. */
const STATUS_TONE: Record<InventoryStatus, 'recalled' | 'no_alert_on_record' | 'neutral'> = {
  flagged: 'recalled',
  no_alert_on_record: 'no_alert_on_record',
  unverified: 'neutral',
};

const field =
  'rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

const PAGE_SIZE_OPTIONS = [10, 25, 50];

function titleCase(value: string) {
  return value.toLowerCase().replace(/(^|\s|[-/])\S/g, (letter) => letter.toUpperCase());
}

function medicineDisplay(value: string) {
  const match = value.match(
    /^(.*?)(\s+\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml)(?:\/\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml))?(?:\s+ip)?)$/i,
  );
  return match
    ? { name: titleCase((match[1] ?? '').trim()), dosage: (match[2] ?? '').trim().toUpperCase() }
    : { name: titleCase(value), dosage: null };
}

export default function Inventory() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const [status, setStatus] = useState<InventoryStatus | ''>('');
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<{ key: SortKey; asc: boolean }>({
    key: 'drugName',
    asc: true,
  });
  const [adding, setAdding] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [newItem, setNewItem] = useState({
    drugName: '',
    batchNumber: '',
    manufacturer: '',
    quantity: '',
  });
  const [addError, setAddError] = useState(false);

  const inventory = useQuery({
    queryKey: ['inventory', { status, query }],
    queryFn: () =>
      inventoryApi.list({
        ...(status ? { status } : {}),
        ...(query ? { q: query } : {}),
        limit: 100,
      }),
  });

  const invalidate = async () => {
    setSelected(new Set());
    await queryClient.invalidateQueries({ queryKey: ['inventory'] });
    await queryClient.invalidateQueries({ queryKey: ['pharmacy'] });
  };

  const check = useMutation({
    mutationFn: (ids: string[]) => inventoryApi.check(ids),
    onSuccess: invalidate,
  });

  const remove = useMutation({
    mutationFn: async (ids: string[]) => {
      for (const id of ids) await inventoryApi.remove(id);
    },
    onSuccess: invalidate,
  });

  const add = useMutation({
    mutationFn: () =>
      inventoryApi.create({
        drugName: newItem.drugName.trim(),
        batchNumber: newItem.batchNumber.trim(),
        manufacturer: newItem.manufacturer.trim(),
        quantity: Number(newItem.quantity) || 0,
      }),
    onSuccess: async () => {
      setNewItem({ drugName: '', batchNumber: '', manufacturer: '', quantity: '' });
      setAdding(false);
      await invalidate();
    },
  });

  // Sorting is client-side: the list is one pharmacy's stock, not the registry.
  const rows = useMemo(() => {
    const data = [...(inventory.data?.results ?? [])];
    data.sort((a, b) => {
      const left = a[sort.key];
      const right = b[sort.key];
      if (left === null) return 1;
      if (right === null) return -1;
      const result =
        typeof left === 'number' && typeof right === 'number'
          ? left - right
          : String(left).localeCompare(String(right));
      return sort.asc ? result : -result;
    });
    return data;
  }, [inventory.data, sort]);

  const visibleRows = useMemo(
    () => rows.slice((page - 1) * pageSize, page * pageSize),
    [page, pageSize, rows],
  );
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  const kpis = [
    {
      label: t('inventory.kpis.total'),
      value: inventory.data?.total ?? rows.length,
      icon: Package,
    },
    {
      label: t('inventory.kpis.lowStock'),
      value: rows.filter((item) => item.quantity <= 10).length,
      icon: AlertTriangle,
    },
    {
      label: t('inventory.kpis.flagged'),
      value: rows.filter((item) => item.status === 'flagged').length,
      icon: AlertTriangle,
    },
    {
      label: t('inventory.kpis.unchecked'),
      value: rows.filter((item) => item.status === 'unverified').length,
      icon: RefreshCw,
    },
  ];

  const toggleSort = (key: SortKey) => {
    setSort((current) => ({ key, asc: current.key === key ? !current.asc : true }));
  };

  const exportCsv = () => {
    downloadCsv(
      `inventory-${new Date().toISOString().slice(0, 10)}.csv`,
      toCsv(
        ['medicine', 'batch_number', 'manufacturer', 'quantity', 'status', 'last_checked'],
        rows.map((item) => [
          item.drugName,
          item.batchNumber,
          item.manufacturer,
          item.quantity,
          item.status,
          item.lastCheckedAt,
        ]),
      ),
    );
  };

  const header = (key: SortKey, labelKey: string) => (
    <th scope="col" className="px-4 py-3 text-left font-medium">
      <button
        type="button"
        onClick={() => {
          toggleSort(key);
        }}
        className="inline-flex items-center gap-1 hover:text-brand-900"
      >
        {t(labelKey)}
        {sort.key === key &&
          (sort.asc ? (
            <ArrowUp aria-hidden className="size-3" />
          ) : (
            <ArrowDown aria-hidden className="size-3" />
          ))}
      </button>
    </th>
  );

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('inventory.title')}</h1>
      <p className="mt-1 max-w-prose text-sm text-slate-600">{t('inventory.lead')}</p>

      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map(({ icon: Icon, label, value }) => (
          <Card
            key={label}
            className="group flex items-center gap-3 p-4 shadow-[0_8px_24px_rgba(15,23,42,0.08)] transition duration-200 hover:-translate-y-1 hover:shadow-[0_16px_32px_rgba(15,23,42,0.14)]"
          >
            <span className="rounded-lg bg-emerald-50 p-2 text-emerald-700">
              <Icon aria-hidden className="size-5" />
            </span>
            <div>
              <p className="text-2xl font-semibold tabular-nums text-slate-900">
                {formatCount(value)}
              </p>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-6 shadow-[0_8px_24px_rgba(15,23,42,0.07)] transition duration-200 hover:shadow-[0_14px_30px_rgba(15,23,42,0.11)]">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <form
            className="flex flex-1 gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setQuery(draft.trim());
              setPage(1);
            }}
          >
            <label className="relative flex min-w-0 flex-1 items-center">
              <Search aria-hidden className="absolute left-3 size-4 text-slate-400" />
              <span className="sr-only">{t('inventory.search')}</span>
              <input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder={t('inventory.search')}
                autoCorrect="off"
                spellCheck={false}
                className={`w-full pl-9 ${field}`}
              />
            </label>
            <Button type="submit" size="sm">
              {t('registry.submit')}
            </Button>
          </form>

          <div className="flex shrink-0 flex-wrap gap-2">
            <Button
              size="sm"
              onClick={() => {
                setAdding((open) => !open);
              }}
            >
              <Plus aria-hidden className="size-4" />
              {t('inventory.add.open')}
            </Button>
            <Button variant="secondary" size="sm" onClick={exportCsv}>
              <Download aria-hidden className="size-4" />
              {t('inventory.export')}
            </Button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Filter aria-hidden className="size-3.5" />
            {t('inventory.filters.label')}
          </span>
          {(['', ...STATUSES] as const).map((value) => (
            <button
              key={value || 'all'}
              type="button"
              onClick={() => {
                setStatus(value);
                setPage(1);
                setSelected(new Set());
              }}
              className={cn(
                'rounded-full px-3 py-1.5 text-sm font-medium transition',
                status === value
                  ? 'bg-emerald-600 text-white shadow-sm'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200',
              )}
            >
              {value === '' ? t('inventory.filters.all') : t(`inventory.filters.${value}`)}
            </button>
          ))}
        </div>

        {adding && (
          <form
            className="mt-4 grid gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-5"
            onSubmit={(event) => {
              event.preventDefault();
              const ok =
                newItem.drugName.trim() &&
                newItem.batchNumber.trim() &&
                newItem.manufacturer.trim();
              setAddError(!ok);
              if (!ok) return;
              add.mutate();
            }}
          >
            <input
              value={newItem.drugName}
              onChange={(event) => {
                setNewItem((c) => ({ ...c, drugName: event.target.value }));
              }}
              placeholder={t('inventory.add.medicine')}
              className={field}
            />
            <input
              value={newItem.batchNumber}
              onChange={(event) => {
                setNewItem((c) => ({ ...c, batchNumber: event.target.value }));
              }}
              placeholder={t('inventory.add.batch')}
              autoCapitalize="characters"
              autoCorrect="off"
              className={field}
            />
            <input
              value={newItem.manufacturer}
              onChange={(event) => {
                setNewItem((c) => ({ ...c, manufacturer: event.target.value }));
              }}
              placeholder={t('inventory.add.manufacturer')}
              className={field}
            />
            <input
              value={newItem.quantity}
              onChange={(event) => {
                setNewItem((c) => ({ ...c, quantity: event.target.value }));
              }}
              placeholder={t('inventory.add.quantity')}
              inputMode="numeric"
              className={field}
            />
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={add.isPending}>
                {t('inventory.add.submit')}
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setAdding(false);
                  setAddError(false);
                }}
              >
                {t('inventory.add.cancel')}
              </Button>
            </div>
            {addError && (
              <p role="alert" className="text-sm text-danger sm:col-span-5">
                {t('inventory.add.required')}
              </p>
            )}
          </form>
        )}
      </Card>

      {selected.size > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <p className="text-sm text-slate-600">
            {t('inventory.selected', { count: selected.size })}
          </p>
          <Button
            size="sm"
            disabled={check.isPending}
            onClick={() => {
              check.mutate([...selected]);
            }}
          >
            <RefreshCw aria-hidden className="size-4" />
            {check.isPending ? t('inventory.checking') : t('inventory.check')}
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={remove.isPending}
            onClick={() => {
              if (!window.confirm(t('inventory.deleteConfirm', { count: selected.size }))) return;
              remove.mutate([...selected]);
            }}
          >
            <Trash2 aria-hidden className="size-4" />
            {t('inventory.delete')}
          </Button>
        </div>
      )}

      {inventory.isError && (
        <Card className="mt-4 shadow-[0_8px_24px_rgba(15,23,42,0.07)] transition duration-200 hover:shadow-[0_14px_30px_rgba(15,23,42,0.11)]">
          <p className="text-sm text-slate-600">{t('inventory.error')}</p>
        </Card>
      )}

      {inventory.data && rows.length === 0 && (
        <Card className="mt-4 shadow-[0_8px_24px_rgba(15,23,42,0.07)] transition duration-200 hover:shadow-[0_14px_30px_rgba(15,23,42,0.11)]">
          {status || query ? (
            <p className="text-sm text-slate-600">{t('inventory.emptyFiltered')}</p>
          ) : (
            <>
              <h2 className="font-semibold text-brand-900">{t('inventory.empty.title')}</h2>
              <p className="mt-2 text-sm text-slate-600">{t('inventory.empty.body')}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button
                  onClick={() => {
                    setAdding(true);
                  }}
                >
                  {t('inventory.empty.add')}
                </Button>
                <Link to="/pharmacy/bulk-check">
                  <Button variant="secondary">{t('inventory.empty.bulk')}</Button>
                </Link>
              </div>
            </>
          )}
        </Card>
      )}

      {rows.length > 0 && (
        <Card
          flush
          className="mt-4 overflow-x-auto shadow-[0_10px_28px_rgba(15,23,42,0.08)] transition duration-200 hover:shadow-[0_16px_36px_rgba(15,23,42,0.13)]"
        >
          <table className="w-full min-w-[60rem] text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th scope="col" className="w-10 px-4 py-3">
                  <input
                    type="checkbox"
                    aria-label={t('history.selectAll')}
                    checked={
                      visibleRows.length > 0 && visibleRows.every((row) => selected.has(row.id))
                    }
                    onChange={(event) => {
                      setSelected((current) => {
                        const next = new Set(current);
                        visibleRows.forEach((row) => {
                          if (event.target.checked) next.add(row.id);
                          else next.delete(row.id);
                        });
                        return next;
                      });
                    }}
                    className="size-4"
                  />
                </th>
                {header('drugName', 'inventory.columns.medicine')}
                {header('batchNumber', 'inventory.columns.batch')}
                {header('manufacturer', 'inventory.columns.manufacturer')}
                {header('quantity', 'inventory.columns.quantity')}
                <th scope="col" className="px-4 py-3 text-left font-medium">
                  {t('inventory.columns.status')}
                </th>
                {header('lastCheckedAt', 'inventory.columns.lastChecked')}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visibleRows.map((item: InventoryItem) => {
                const medicine = medicineDisplay(item.drugName);
                return (
                  <tr
                    key={item.id}
                    className={cn(
                      'transition hover:bg-[#F8F9FA]',
                      selected.has(item.id) && 'bg-emerald-50/70 hover:bg-emerald-50',
                    )}
                  >
                    <td className="px-4 py-3">
                      <input
                        type="checkbox"
                        aria-label={item.batchNumber}
                        checked={selected.has(item.id)}
                        onChange={() => {
                          setSelected((current) => {
                            const next = new Set(current);
                            if (next.has(item.id)) next.delete(item.id);
                            else next.add(item.id);
                            return next;
                          });
                        }}
                        className="size-4"
                      />
                    </td>
                    <td className="px-4 py-3 font-medium text-brand-900">
                      {item.batchId ? (
                        <Link
                          to={`/batch/${item.batchId}`}
                          className="underline-offset-2 hover:underline"
                        >
                          {medicine.name}
                        </Link>
                      ) : (
                        medicine.name
                      )}
                      {medicine.dosage && (
                        <Badge tone="neutral" className="ml-2">
                          {medicine.dosage}
                        </Badge>
                      )}
                    </td>
                    <td className="px-4 py-3 tabular-nums text-slate-700">{item.batchNumber}</td>
                    <td className="px-4 py-3 text-slate-700">{titleCase(item.manufacturer)}</td>
                    <td className="px-4 py-3 tabular-nums text-slate-700">
                      {item.quantity === 0 ? (
                        <Badge tone="recalled">{t('inventory.outOfStock')}</Badge>
                      ) : (
                        formatCount(item.quantity)
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={STATUS_TONE[item.status]}>
                        {t(`inventory.filters.${item.status}`)}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-600">
                      {item.lastCheckedAt ? formatDate(item.lastCheckedAt) : t('inventory.never')}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="flex flex-col gap-3 border-t border-slate-200 px-4 py-3 text-sm text-slate-600 sm:flex-row sm:items-center sm:justify-between">
            <span>
              {t('inventory.pagination.showing', {
                from: rows.length ? (page - 1) * pageSize + 1 : 0,
                to: Math.min(page * pageSize, rows.length),
                total: rows.length,
              })}
            </span>
            <div className="flex items-center gap-2">
              <label htmlFor="inventory-page-size" className="text-xs text-slate-500">
                {t('inventory.pagination.perPage')}
              </label>
              <select
                id="inventory-page-size"
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value));
                  setPage(1);
                }}
                className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
              >
                {PAGE_SIZE_OPTIONS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
              <div className="flex items-center gap-1" aria-label={t('inventory.pagination.pages')}>
                {Array.from({ length: totalPages }, (_, index) => index + 1).map((pageNumber) => (
                  <button
                    key={pageNumber}
                    type="button"
                    onClick={() => setPage(pageNumber)}
                    className={cn(
                      'size-8 rounded-md text-sm font-medium',
                      page === pageNumber
                        ? 'bg-emerald-600 text-white'
                        : 'text-slate-600 hover:bg-slate-100',
                    )}
                    aria-current={page === pageNumber ? 'page' : undefined}
                  >
                    {pageNumber}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
