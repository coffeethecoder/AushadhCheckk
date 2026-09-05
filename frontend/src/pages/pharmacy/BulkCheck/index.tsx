// P14 — Bulk Check  ·  /pharmacy/bulk-check
//
// Four steps: upload → map columns → preview → results. The mapping step exists
// because a till-system export will not have our column names, and silently
// guessing wrong would check the wrong field.
//
// Nothing is written to inventory until the pharmacist looks at the results and
// says so. A bulk import that quietly rewrote stock records would be very hard
// to undo.
import { useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, FileSpreadsheet, Upload } from 'lucide-react';
import * as inventoryApi from '../../../api/inventory';
import type { BulkCheckResult, BulkRow, Verdict } from '../../../api/types';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardTitle } from '../../../components/ui/Card';
import { cn } from '../../../lib/cn';
import { downloadCsv, guessMapping, parseCsv, toCsv } from '../../../lib/csv';
import { formatCount } from '../../../lib/format';

const FIELDS = ['batchNumber', 'drugName', 'manufacturer', 'quantity'] as const;
type Field = (typeof FIELDS)[number];

const TEMPLATE = toCsv(
  ['batch_number', 'medicine', 'manufacturer', 'quantity'],
  [
    ['AMX5678', 'Amoxicillin 500mg', 'Medcure Pharma Ltd', 240],
    ['PCT1190', 'Paracetamol 500mg IP', 'Sun Pharmaceutical Industries Ltd', 500],
  ],
);

export default function BulkCheck() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [headers, setHeaders] = useState<string[]>([]);
  const [raw, setRaw] = useState<string[][]>([]);
  const [mapping, setMapping] = useState<Record<string, number>>({});
  const [dragging, setDragging] = useState(false);
  const [imported, setImported] = useState<number | null>(null);

  const readFile = async (file: File | undefined) => {
    if (!file) return;
    const parsed = parseCsv(await file.text());
    setHeaders(parsed.headers);
    setRaw(parsed.rows);
    // Best-effort match, so a well-named export needs no manual mapping at all.
    setMapping(guessMapping(parsed.headers));
    setImported(null);
    check.reset();
  };

  /** Apply the column mapping and flag rows that cannot be used. */
  const rows: BulkRow[] = useMemo(() => {
    const batchIndex = mapping.batchNumber;
    return raw.map((cells, index) => {
      const pick = (field: Field) => {
        const at = mapping[field];
        return at === undefined ? null : (cells[at]?.trim() ?? null);
      };
      const batchNumber = batchIndex === undefined ? '' : (cells[batchIndex]?.trim() ?? '');
      const quantityRaw = pick('quantity');
      const quantity = quantityRaw === null || quantityRaw === '' ? null : Number(quantityRaw);

      let error: string | null = null;
      if (!batchNumber) error = t('bulk.errors.noBatch');
      else if (quantity !== null && Number.isNaN(quantity)) error = t('bulk.errors.badQuantity');

      return {
        rowNumber: index + 1,
        batchNumber,
        drugName: pick('drugName'),
        manufacturer: pick('manufacturer'),
        quantity: quantity !== null && Number.isNaN(quantity) ? null : quantity,
        error,
      };
    });
  }, [raw, mapping, t]);

  const validRows = rows.filter((row) => row.error === null);
  const errorRows = rows.filter((row) => row.error !== null);

  const check = useMutation({
    mutationFn: () => inventoryApi.bulkCheck(validRows),
  });

  const importRows = useMutation({
    mutationFn: (results: BulkCheckResult[]) => inventoryApi.importRows(results),
    onSuccess: async (result) => {
      setImported(result.imported);
      await queryClient.invalidateQueries({ queryKey: ['inventory'] });
      await queryClient.invalidateQueries({ queryKey: ['pharmacy'] });
    },
  });

  const results = check.data ?? [];
  const grouped: Record<Verdict, BulkCheckResult[]> = {
    recalled: results.filter((row) => row.verdict === 'recalled'),
    no_alert_on_record: results.filter((row) => row.verdict === 'no_alert_on_record'),
    not_in_registry: results.filter((row) => row.verdict === 'not_in_registry'),
  };

  const reset = () => {
    setHeaders([]);
    setRaw([]);
    setMapping({});
    setImported(null);
    check.reset();
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 lg:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('bulk.title')}</h1>
      <p className="mt-1 max-w-prose text-sm text-slate-600">{t('bulk.lead')}</p>
      {headers.length === 0 && (
        <div className="mt-6 flex flex-col gap-4 rounded-xl border border-slate-200 bg-white px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg bg-brand-50">
              <FileSpreadsheet aria-hidden className="size-5 text-brand-800" />
            </div>

            <div>
              <p className="text-sm font-semibold text-slate-900">Pharmacy inventory check</p>

              <p className="mt-0.5 text-xs text-slate-500">
                Upload your stock list to check batches against the registry.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-500">
            <span className="size-2 rounded-full bg-emerald-500" />
            Registry available
          </div>
        </div>
      )}

      {/* Step 1 — upload */}
      {headers.length === 0 && (
        <Card className="mt-6">
          {/* Upload card heading */}
          <div className="mb-5 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Upload stock list</h2>
              <p className="mt-1 text-sm text-slate-500">
                Upload your pharmacy inventory CSV to check batches against the registry.
              </p>
            </div>

            <span className="hidden rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-600 sm:inline-flex">
              CSV
            </span>
          </div>

          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => {
              setDragging(false);
            }}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              void readFile(event.dataTransfer.files[0]);
            }}
            className={cn(
              'rounded-xl border-2 border-dashed p-12 text-center transition',
              dragging
                ? 'border-brand-500 bg-brand-50 shadow-sm'
                : 'border-slate-300 bg-slate-50/40 hover:border-brand-300 hover:bg-brand-50/30',
            )}
          >
            <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-white shadow-sm ring-1 ring-slate-200">
              <Upload aria-hidden className="size-6 text-brand-700" />
            </div>

            <p className="mt-4 text-sm font-medium text-slate-800">{t('bulk.drop')}</p>

            <p className="mt-1 text-xs text-slate-500">Drop your pharmacy stock CSV here</p>

            <Button variant="secondary" className="mt-5" onClick={() => inputRef.current?.click()}>
              <FileSpreadsheet aria-hidden className="size-4" />
              {t('bulk.choose')}
            </Button>

            <input
              ref={inputRef}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              onChange={(event) => {
                void readFile(event.target.files?.[0]);
                event.target.value = '';
              }}
            />

            {/* Small supporting information */}
            <div className="mt-5 flex flex-wrap items-center justify-center gap-x-4 gap-y-2 text-xs text-slate-500">
              <span>CSV file</span>
              <span className="text-slate-300">•</span>
              <span>Batch numbers</span>
              <span className="text-slate-300">•</span>
              <span>Medicine details</span>
            </div>
          </div>

          {/* Template download card */}
          <div className="mt-5 flex flex-col gap-3 rounded-lg bg-slate-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-medium text-slate-800">Don't have a stock CSV ready?</p>
              <p className="mt-0.5 text-xs text-slate-500">Start with the AushadhCheck template.</p>
            </div>

            <button
              type="button"
              onClick={() => {
                downloadCsv('aushadhcheck-stock-template.csv', TEMPLATE);
              }}
              className="inline-flex items-center gap-1.5 text-sm font-medium text-info underline underline-offset-2 hover:no-underline"
            >
              <Download aria-hidden className="size-4" />
              {t('bulk.template')}
            </button>
          </div>
        </Card>
      )}

      {/* Step 2 — column mapping */}
      {headers.length > 0 && results.length === 0 && (
        <>
          <Card className="mt-6">
            <CardTitle>{t('bulk.mapping.title')}</CardTitle>
            <p className="mt-1 text-sm text-slate-600">{t('bulk.mapping.lead')}</p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {FIELDS.map((fieldName) => (
                <label key={fieldName} className="text-sm text-slate-700">
                  <span className="block font-medium text-slate-800">
                    {t(
                      `inventory.add.${fieldName === 'batchNumber' ? 'batch' : fieldName === 'drugName' ? 'medicine' : fieldName}`,
                    )}
                    {fieldName === 'batchNumber' && ' *'}
                  </span>
                  <select
                    value={mapping[fieldName] ?? ''}
                    onChange={(event) => {
                      const value = event.target.value;
                      setMapping((current) => {
                        const next = { ...current };
                        if (value === '') delete next[fieldName];
                        else next[fieldName] = Number(value);
                        return next;
                      });
                    }}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
                  >
                    <option value="">{t('bulk.mapping.none')}</option>
                    {headers.map((header, index) => (
                      <option key={header + String(index)} value={index}>
                        {header}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>

            {mapping.batchNumber === undefined && (
              <p role="alert" className="mt-3 text-sm text-danger">
                {t('bulk.mapping.batchRequired')}
              </p>
            )}
          </Card>

          {/* Step 3 — preview */}
          <Card flush className="mt-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 p-5">
              <CardTitle>{t('bulk.preview.title')}</CardTitle>
              <p className="text-sm text-slate-600">
                {t('bulk.preview.rows', { valid: validRows.length, total: rows.length })}
              </p>
            </div>

            {errorRows.length > 0 && (
              <p className="border-b border-verdict-no-alert-border bg-verdict-no-alert-bg px-5 py-3 text-sm text-slate-800">
                {t('bulk.preview.errors', { count: errorRows.length })}
              </p>
            )}

            <div className="overflow-x-auto">
              <table className="w-full min-w-[44rem] text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-slate-500">
                    <th className="px-4 py-2.5 font-medium">{t('bulk.preview.row')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('inventory.columns.batch')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('inventory.columns.medicine')}</th>
                    <th className="px-4 py-2.5 font-medium">
                      {t('inventory.columns.manufacturer')}
                    </th>
                    <th className="px-4 py-2.5 font-medium">{t('inventory.columns.quantity')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {rows.slice(0, 20).map((row) => (
                    <tr key={row.rowNumber} className={row.error ? 'bg-verdict-no-alert-bg' : ''}>
                      <td className="px-4 py-2.5 tabular-nums text-slate-500">{row.rowNumber}</td>
                      <td className="px-4 py-2.5 tabular-nums text-slate-800">
                        {row.batchNumber || '—'}
                        {row.error && (
                          <span className="ml-2 text-xs text-verdict-no-alert">{row.error}</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-slate-700">{row.drugName ?? '—'}</td>
                      <td className="px-4 py-2.5 text-slate-700">{row.manufacturer ?? '—'}</td>
                      <td className="px-4 py-2.5 tabular-nums text-slate-700">
                        {row.quantity ?? '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              size="lg"
              disabled={validRows.length === 0 || check.isPending}
              onClick={() => {
                check.mutate();
              }}
            >
              {check.isPending
                ? t('bulk.running')
                : t('bulk.run', { count: formatCount(validRows.length) })}
            </Button>
            <Button variant="ghost" size="lg" onClick={reset}>
              {t('bulk.startOver')}
            </Button>
          </div>
        </>
      )}

      {/* Step 4 — results */}
      {results.length > 0 && (
        <>
          <div className="mt-6 grid gap-3 sm:grid-cols-3">
            {(
              [
                ['recalled', 'bulk.results.flagged'],
                ['no_alert_on_record', 'bulk.results.clear'],
                ['not_in_registry', 'bulk.results.unmatched'],
              ] as const
            ).map(([verdict, labelKey]) => (
              <Card
                key={verdict}
                className={
                  verdict === 'recalled' && grouped[verdict].length > 0
                    ? 'border-verdict-recalled-border bg-verdict-recalled-bg'
                    : undefined
                }
              >
                <p className="text-2xl font-semibold tabular-nums text-brand-900">
                  {formatCount(grouped[verdict].length)}
                </p>
                <p className="mt-1 text-sm text-slate-600">{t(labelKey)}</p>
              </Card>
            ))}
          </div>

          {/* The count of "no alert on record" is the one most likely to be
              misread as a pass. Say what it means, right under the number. */}
          <p className="mt-2 text-xs text-slate-500">{t('bulk.results.note')}</p>

          <Card flush className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[48rem] text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="px-4 py-3 font-medium">{t('inventory.columns.batch')}</th>
                  <th className="px-4 py-3 font-medium">{t('inventory.columns.medicine')}</th>
                  <th className="px-4 py-3 font-medium">{t('flaggedPage.reason')}</th>
                  <th className="px-4 py-3 font-medium">{t('inventory.columns.status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[
                  ...grouped.recalled,
                  ...grouped.not_in_registry,
                  ...grouped.no_alert_on_record,
                ].map((row) => (
                  <tr key={row.rowNumber} className="transition hover:bg-slate-50">
                    <td className="px-4 py-3 tabular-nums text-slate-800">{row.batchNumber}</td>
                    <td className="px-4 py-3 text-slate-700">
                      {row.batchId ? (
                        <Link
                          to={`/batch/${row.batchId}`}
                          className="font-medium text-brand-900 underline-offset-2 hover:underline"
                        >
                          {row.drugName ?? row.batchNumber}
                        </Link>
                      ) : (
                        (row.drugName ?? '—')
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{row.nsqReason ?? '—'}</td>
                    <td className="px-4 py-3">
                      <Badge tone={row.verdict}>{t(`verdict.${row.verdict}`)}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          {imported !== null && (
            <p className="mt-3 text-sm text-slate-700">
              {t('bulk.results.imported', { count: formatCount(imported) })}
            </p>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              disabled={importRows.isPending || imported !== null}
              onClick={() => {
                importRows.mutate(results);
              }}
            >
              {importRows.isPending ? t('bulk.results.importing') : t('bulk.results.import')}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                downloadCsv(
                  `bulk-check-${new Date().toISOString().slice(0, 10)}.csv`,
                  toCsv(
                    ['batch_number', 'medicine', 'manufacturer', 'result', 'finding'],
                    results.map((row) => [
                      row.batchNumber,
                      row.drugName,
                      row.manufacturer,
                      row.verdict,
                      row.nsqReason,
                    ]),
                  ),
                );
              }}
            >
              <Download aria-hidden className="size-4" />
              {t('bulk.results.export')}
            </Button>
            <Button variant="ghost" onClick={reset}>
              {t('bulk.startOver')}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
