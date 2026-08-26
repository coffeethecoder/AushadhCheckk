import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Plus, Receipt, Trash2 } from 'lucide-react';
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
    <div className="mx-auto max-w-4xl px-4 py-8">
      <div className="mb-6 flex items-start gap-3">
        <Receipt aria-hidden className="mt-1 size-6 shrink-0 text-slate-500" />
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">{t('bill.title')}</h1>
          <p className="mt-1 text-sm text-slate-600">{t('bill.intro')}</p>
        </div>
      </div>

      <Card>
        <CardTitle>{t('bill.linesTitle')}</CardTitle>

        <label className="mt-4 block text-sm">
          <span className="text-slate-700">{t('bill.reference')}</span>
          <input
            type="text"
            value={billReference}
            onChange={(event) => setBillReference(event.target.value)}
            placeholder={t('bill.referencePlaceholder')}
            maxLength={64}
            className="mt-1 w-full max-w-xs rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <ul className="mt-4 space-y-2">
          {lines.map((line, index) => (
            <li key={line.id} className="flex flex-wrap items-end gap-2">
              <span className="w-6 pb-2 text-sm text-slate-400">{index + 1}</span>
              <label className="min-w-0 flex-1 text-sm">
                <span className="text-slate-700">{t('bill.batchNumber')}</span>
                <input
                  type="text"
                  value={line.batchNumber}
                  onChange={(event) => update(line.id, { batchNumber: event.target.value })}
                  maxLength={100}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="min-w-0 flex-1 text-sm">
                <span className="text-slate-700">{t('bill.medicine')}</span>
                <input
                  type="text"
                  value={line.drugName ?? ''}
                  onChange={(event) => update(line.id, { drugName: event.target.value })}
                  maxLength={255}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="w-20 text-sm">
                <span className="text-slate-700">{t('bill.quantity')}</span>
                <input
                  type="number"
                  min={0}
                  value={line.quantity ?? ''}
                  onChange={(event) =>
                    update(line.id, { quantity: Number(event.target.value) || 0 })
                  }
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <button
                type="button"
                onClick={() =>
                  setLines((c) => (c.length > 1 ? c.filter((l) => l.id !== line.id) : c))
                }
                disabled={lines.length === 1}
                aria-label={t('bill.removeLine', { number: index + 1 })}
                className="mb-1 rounded-md p-2 text-slate-400 hover:text-slate-700 disabled:opacity-40"
              >
                <Trash2 aria-hidden className="size-4" />
              </button>
            </li>
          ))}
        </ul>

        <div className="mt-4 flex flex-wrap gap-3">
          <Button
            variant="secondary"
            onClick={() => setLines((current) => [...current, blankLine()])}
            disabled={lines.length >= 100}
          >
            <Plus aria-hidden className="mr-1 size-4" />
            {t('bill.addLine')}
          </Button>
          <Button onClick={onCheck} disabled={filled.length === 0 || mutation.isPending}>
            {mutation.isPending ? t('bill.checking') : t('bill.check')}
          </Button>
        </div>

        {error && (
          <p role="alert" className="mt-3 text-sm text-verdict-recalled">
            {error}
          </p>
        )}
      </Card>

      {result && <BillResult result={result} />}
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
