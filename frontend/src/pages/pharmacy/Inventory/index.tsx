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
import { ArrowDown, ArrowUp, Download, Plus, RefreshCw, Trash2 } from 'lucide-react';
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

      <Card className="mt-6">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
          <form
            className="flex flex-1 gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setQuery(draft.trim());
            }}
          >
            <input
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
              }}
              placeholder={t('inventory.search')}
              autoCorrect="off"
              spellCheck={false}
              className={`w-full ${field}`}
            />
            <Button type="submit" size="sm">
              {t('registry.submit')}
            </Button>
          </form>

          <div className="flex flex-wrap gap-2">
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

        {/* Status filter chips */}
        <div className="mt-4 flex flex-wrap gap-2">
          {(['', ...STATUSES] as const).map((value) => (
            <button
              key={value || 'all'}
              type="button"
              onClick={() => {
                setStatus(value);
                setSelected(new Set());
              }}
              className={cn(
                'rounded-full px-3 py-1.5 text-sm font-medium transition',
                status === value
                  ? 'bg-brand-900 text-white'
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
        <Card className="mt-4">
          <p className="text-sm text-slate-600">{t('inventory.error')}</p>
        </Card>
      )}

      {inventory.data && rows.length === 0 && (
        <Card className="mt-4">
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
        <Card flush className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[60rem] text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th scope="col" className="w-10 px-4 py-3">
                  <input
                    type="checkbox"
                    aria-label={t('history.selectAll')}
                    checked={selected.size === rows.length}
                    onChange={(event) => {
                      setSelected(
                        event.target.checked ? new Set(rows.map((row) => row.id)) : new Set(),
                      );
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
              {rows.map((item: InventoryItem) => (
                <tr key={item.id} className="transition hover:bg-slate-50">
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
                        {item.drugName}
                      </Link>
                    ) : (
                      item.drugName
                    )}
                  </td>
                  <td className="px-4 py-3 tabular-nums text-slate-700">{item.batchNumber}</td>
                  <td className="px-4 py-3 text-slate-700">{item.manufacturer}</td>
                  <td className="px-4 py-3 tabular-nums text-slate-700">
                    {formatCount(item.quantity)}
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
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
