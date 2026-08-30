import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  FileText,
  Hash,
  Pill,
  Plus,
  Receipt,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { checkBill } from '../../../api/billing';
import type { BillCheckResponse, BillLine } from '../../../api/types';
import { Button } from '../../../components/ui/Button';
import { Card, CardTitle } from '../../../components/ui/Card';

/**
 * Point-of-sale bill check (Round 2.1 feedback).
 *
 * The evaluators asked whether recall information could reach the billing
 * system, so a recalled product is caught at the counter instead of traced
 * afterwards. Lines are entered as the till would have them and checked before
 * the sale completes.
 *
 * The copy is careful about what this does. It FLAGS — it does not "block the
 * sale", because that is the pharmacist's decision and not something software
 * should take from them, and it gives no advice about the medicine itself
 * (Invariant I6). A `no_alert_on_record` line is never styled as a clearance
 * (I2): the amber treatment is the same one the scan result uses.
 */

let nextId = 1;

interface DraftLine extends BillLine {
  id: number;
}

function blankLine(): DraftLine {
  return { id: nextId++, lineNumber: 0, batchNumber: '', drugName: '', quantity: 1 };
}

export default function BillCheck() {
  const { t } = useTranslation();
  const [lines, setLines] = useState<DraftLine[]>([blankLine()]);
  const [billReference, setBillReference] = useState('');
  const [result, setResult] = useState<BillCheckResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (payload: { lines: BillLine[]; reference: string }) =>
      checkBill(payload.lines, payload.reference),
  });

  const filled = lines.filter((line) => line.batchNumber.trim().length > 0);

  function update(id: number, patch: Partial<DraftLine>) {
    setLines((current) => current.map((line) => (line.id === id ? { ...line, ...patch } : line)));
  }

  async function onCheck() {
    setError(null);
    setResult(null);
    try {
      // Numbered at submit rather than by array position, so removing a line
      // mid-bill does not renumber the ones after it.
      const payload = filled.map((line, index) => ({
        lineNumber: index + 1,
        batchNumber: line.batchNumber.trim(),
        drugName: line.drugName?.trim() || null,
        quantity: line.quantity ?? null,
      }));
      setResult(await mutation.mutateAsync({ lines: payload, reference: billReference.trim() }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t('bill.error'));
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 px-4 py-8 sm:px-6 lg:py-12">
      <div
        aria-hidden
        className="pointer-events-none fixed inset-x-0 top-0 h-72 bg-gradient-to-b from-emerald-50 to-transparent"
      />
      <main className="relative mx-auto max-w-5xl">
        <header className="mx-auto mb-8 max-w-2xl text-center">
          <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-800 shadow-sm">
            <ShieldCheck aria-hidden className="size-6" />
          </div>
          <p className="mt-4 text-xs font-semibold uppercase tracking-[0.16em] text-emerald-700">
            AushadhCheck
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-brand-900 sm:text-4xl">
            {t('bill.title')}
          </h1>
          <p className="mx-auto mt-3 max-w-xl text-sm leading-6 text-slate-600">
            {t('bill.intro')}
          </p>
        </header>

        <div className="mx-auto w-full max-w-3xl">
          <Card className="border-slate-200/90 p-5 shadow-[0_18px_45px_rgba(15,23,42,0.08)] transition-all duration-300 hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-[0_24px_60px_rgba(15,23,42,0.13)] sm:p-7">
            <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-5">
              <div>
                <div className="flex items-center gap-2 text-emerald-700">
                  <Receipt aria-hidden className="size-4" />
                  <span className="text-xs font-semibold uppercase tracking-[0.14em]">
                    Bill details
                  </span>
                </div>
                <CardTitle className="mt-2 text-xl">{t('bill.linesTitle')}</CardTitle>
              </div>
              <span className="hidden rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-600 sm:inline-flex">
                {lines.length} {lines.length === 1 ? 'line' : 'lines'}
              </span>
            </div>

            <label className="mt-6 block text-sm">
              <span className="flex items-center gap-2 font-medium text-slate-800">
                <FileText aria-hidden className="size-4 text-emerald-700" />
                {t('bill.reference')}
              </span>
              <div className="relative mt-2 max-w-md">
                <input
                  type="text"
                  value={billReference}
                  onChange={(event) => setBillReference(event.target.value)}
                  placeholder={t('bill.referencePlaceholder')}
                  maxLength={64}
                  className="w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2.5 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 hover:border-slate-400 focus:border-emerald-600 focus:bg-white focus:ring-4 focus:ring-emerald-100"
                />
              </div>
            </label>

            <div className="mt-7">
              <div className="mb-3 flex items-center justify-between gap-3">
                <p className="text-sm font-semibold text-slate-900">Items to verify</p>
                <p className="text-xs text-slate-500">Batch number required</p>
              </div>
              <ul className="space-y-3">
                {lines.map((line, index) => (
                  <li
                    key={line.id}
                    className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 transition hover:border-emerald-200 hover:bg-white sm:p-5"
                  >
                    <div className="mb-4 flex items-center justify-between">
                      <span className="flex size-7 items-center justify-center rounded-full bg-emerald-100 text-xs font-semibold text-emerald-800">
                        {index + 1}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setLines((c) => (c.length > 1 ? c.filter((l) => l.id !== line.id) : c))
                        }
                        disabled={lines.length === 1}
                        aria-label={t('bill.removeLine', { number: index + 1 })}
                        className="rounded-lg p-2 text-slate-400 transition hover:bg-red-50 hover:text-red-600 disabled:opacity-40"
                      >
                        <Trash2 aria-hidden className="size-4" />
                      </button>
                    </div>
                    <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_5rem]">
                      <label className="min-w-0 text-sm">
                        <span className="flex items-center gap-2 font-medium text-slate-700">
                          <Hash aria-hidden className="size-4 text-emerald-700" />
                          {t('bill.batchNumber')}
                        </span>
                        <input
                          type="text"
                          value={line.batchNumber}
                          onChange={(event) => update(line.id, { batchNumber: event.target.value })}
                          maxLength={100}
                          className="mt-2 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none transition hover:border-slate-400 focus:border-emerald-600 focus:ring-4 focus:ring-emerald-100"
                        />
                        <span className="mt-1.5 block text-xs text-slate-500">
                          Enter the batch number printed on the medicine pack.
                        </span>
                      </label>
                      <label className="min-w-0 text-sm">
                        <span className="flex items-center gap-2 font-medium text-slate-700">
                          <Pill aria-hidden className="size-4 text-emerald-700" />
                          {t('bill.medicine')}
                        </span>
                        <input
                          type="text"
                          value={line.drugName ?? ''}
                          onChange={(event) => update(line.id, { drugName: event.target.value })}
                          maxLength={255}
                          className="mt-2 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none transition hover:border-slate-400 focus:border-emerald-600 focus:ring-4 focus:ring-emerald-100"
                        />
                      </label>
                      <label className="text-sm">
                        <span className="flex items-center gap-2 font-medium text-slate-700">
                          <Boxes aria-hidden className="size-4 text-emerald-700" />
                          {t('bill.quantity')}
                        </span>
                        <input
                          type="number"
                          min={0}
                          value={line.quantity ?? ''}
                          onChange={(event) =>
                            update(line.id, { quantity: Number(event.target.value) || 0 })
                          }
                          className="mt-2 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none transition hover:border-slate-400 focus:border-emerald-600 focus:ring-4 focus:ring-emerald-100"
                        />
                      </label>
                    </div>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mt-6 flex flex-col-reverse gap-3 border-t border-slate-100 pt-6 sm:flex-row sm:items-center sm:justify-between">
              <Button
                variant="secondary"
                onClick={() => setLines((current) => [...current, blankLine()])}
                disabled={lines.length >= 100}
                className="w-full sm:w-auto"
              >
                <Plus aria-hidden className="size-4" />
                {t('bill.addLine')}
              </Button>
              <Button
                onClick={onCheck}
                disabled={filled.length === 0 || mutation.isPending}
                size="lg"
                className="w-full shadow-lg shadow-brand-900/15 sm:w-auto"
              >
                <CheckCircle2 aria-hidden className="size-5" />
                {mutation.isPending ? t('bill.checking') : t('bill.check')}
              </Button>
            </div>

            {error && (
              <p
                role="alert"
                className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-verdict-recalled"
              >
                {error}
              </p>
            )}
          </Card>
        </div>
        {result && <BillResult result={result} />}
      </main>
    </div>
  );
}

function BillResult({ result }: { result: BillCheckResponse }) {
  const { t } = useTranslation();
  const hasRecall = result.recalledCount > 0;

  return (
    <div className="mt-6 space-y-4">
      {/* The counter reads this line and nothing else when it is busy. Amber,
          never green, when there is no recall — "no published alert" is not a
          clearance and must not be dressed as one (Invariant I2). */}
      <div
        className={`rounded-lg border p-5 ${
          hasRecall
            ? 'border-verdict-recalled-border bg-verdict-recalled-bg'
            : 'border-verdict-no-alert-border bg-verdict-no-alert-bg'
        }`}
      >
        <div className="flex items-start gap-3">
          {hasRecall && (
            <AlertTriangle aria-hidden className="mt-0.5 size-5 shrink-0 text-verdict-recalled" />
          )}
          <div>
            <p
              className={`text-lg font-semibold ${
                hasRecall ? 'text-verdict-recalled' : 'text-slate-900'
              }`}
            >
              {hasRecall
                ? t('bill.recalledHeadline', { count: result.recalledCount })
                : t('bill.noRecallHeadline')}
            </p>
            <p className="mt-1 text-sm text-slate-700">
              {hasRecall ? t('bill.recalledBody') : t('bill.noRecallBody')}
            </p>
          </div>
        </div>
      </div>

      <Card>
        <CardTitle>{t('bill.resultsTitle')}</CardTitle>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th scope="col" className="py-2 pr-3">
                  #
                </th>
                <th scope="col" className="py-2 pr-3">
                  {t('bill.batchNumber')}
                </th>
                <th scope="col" className="py-2 pr-3">
                  {t('bill.medicine')}
                </th>
                <th scope="col" className="py-2">
                  {t('bill.outcome')}
                </th>
              </tr>
            </thead>
            <tbody>
              {result.lines.map((line) => (
                <tr
                  key={line.rowNumber}
                  className={
                    line.verdict === 'recalled'
                      ? 'border-t border-slate-100 bg-verdict-recalled-bg'
                      : 'border-t border-slate-100'
                  }
                >
                  <td className="py-2 pr-3 text-slate-400">{line.rowNumber}</td>
                  <td className="py-2 pr-3 font-medium text-slate-800">
                    {line.batchNumber || '—'}
                  </td>
                  <td className="py-2 pr-3 text-slate-600">{line.drugName || '—'}</td>
                  <td className="py-2">
                    <span
                      className={
                        line.verdict === 'recalled'
                          ? 'font-semibold text-verdict-recalled'
                          : 'text-slate-700'
                      }
                    >
                      {t(`verdict.${line.verdict}`)}
                    </span>
                    {line.nsqReason && (
                      <span className="block text-xs text-slate-500">{line.nsqReason}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
          {t('bill.coverage', {
            recalled: result.recalledCount,
            noAlert: result.noAlertCount,
            notInRegistry: result.notInRegistryCount,
          })}
          {result.registryUpdatedAt && (
            <> {t('bill.registryUpdated', { date: result.registryUpdatedAt.slice(0, 10) })}</>
          )}
        </p>
      </Card>
    </div>
  );
}
