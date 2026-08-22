// P14 — Report a problem  ·  /report
//
// NOT in the §8 page list. Added because P7 State A offers a report action and
// the team's mockup has a report form, but neither had a route or an endpoint.
//
// Two naming decisions worth keeping:
//   1. This is NOT the "backward channel". That name means the re-check-and-
//      notify system in L5, and reusing it here muddles the differentiator.
//   2. This does NOT file anything with a regulator. We link out to PvPI for
//      that. Telling a user we reported their medicine to CDSCO when we have
//      not would be indefensible.
//
// Reached bare, or with context: /report?batch=ABC1234&scan=<id>&record=<id>
// The `kind` param preselects the radio when the entry point implies one.
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import * as reportsApi from '../../api/reports';
import type { ReportKind } from '../../api/reports';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { cn } from '../../lib/cn';

const KINDS: ReportKind[] = ['suspected_quality_issue', 'registry_data_error', 'app_problem'];

const MIN_DESCRIPTION = 10;

/** Official pharmacovigilance route. We link out; we never proxy a filing. */
const PVPI_URL = 'https://ipc.gov.in/PvPI/pv_home.html';

function isReportKind(value: string): value is ReportKind {
  return (KINDS as string[]).includes(value);
}

export default function Report() {
  const { t } = useTranslation();
  const [params] = useSearchParams();

  const requestedKind = params.get('kind') ?? '';
  const [kind, setKind] = useState<ReportKind>(
    isReportKind(requestedKind) ? requestedKind : 'suspected_quality_issue',
  );
  const [batchNumber, setBatchNumber] = useState(params.get('batch') ?? '');
  const [description, setDescription] = useState('');
  const [email, setEmail] = useState('');
  const [touched, setTouched] = useState(false);

  const scanId = params.get('scan');
  const batchId = params.get('record');

  const submit = useMutation({
    mutationFn: () =>
      reportsApi.submit({
        kind,
        description: description.trim(),
        ...(batchNumber.trim() ? { batchNumber: batchNumber.trim() } : {}),
        ...(scanId ? { scanId } : {}),
        ...(batchId ? { batchId } : {}),
        ...(email.trim() ? { contactEmail: email.trim() } : {}),
      }),
  });

  const invalid = touched && description.trim().length < MIN_DESCRIPTION;

  const field =
    'mt-1 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  if (submit.isSuccess) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12 sm:px-6">
        <Card>
          <CardTitle>{t('report.success.title')}</CardTitle>
          <p className="mt-2 text-sm text-slate-700">
            {t('report.success.body', { reference: submit.data.reference })}
          </p>
          <Link to="/" className="mt-4 inline-block">
            <Button variant="secondary">{t('report.success.back')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('report.title')}</h1>
      <p className="mt-2 max-w-prose text-sm text-slate-600">{t('report.lead')}</p>

      <form
        className="mt-6"
        onSubmit={(event) => {
          event.preventDefault();
          setTouched(true);
          if (description.trim().length < MIN_DESCRIPTION) return;
          submit.mutate();
        }}
      >
        <fieldset>
          <legend className="text-sm font-medium text-slate-800">{t('report.kindLabel')}</legend>
          <div className="mt-2 space-y-2">
            {KINDS.map((option) => (
              <label
                key={option}
                className={cn(
                  'flex cursor-pointer items-center gap-3 rounded-lg border p-3 text-sm transition',
                  kind === option
                    ? 'border-brand-500 bg-brand-50 text-brand-900'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50',
                )}
              >
                <input
                  type="radio"
                  name="kind"
                  value={option}
                  checked={kind === option}
                  onChange={() => {
                    setKind(option);
                  }}
                  className="size-4"
                />
                {t(`report.kinds.${option}`)}
              </label>
            ))}
          </div>
        </fieldset>

        <label className="mt-5 block">
          <span className="text-sm font-medium text-slate-800">{t('report.contextLabel')}</span>
          <input
            value={batchNumber}
            onChange={(event) => {
              setBatchNumber(event.target.value);
            }}
            autoCapitalize="characters"
            autoCorrect="off"
            spellCheck={false}
            className={field}
          />
          <span className="mt-1 block text-xs text-slate-500">{t('report.contextHint')}</span>
        </label>

        <label className="mt-5 block">
          <span className="text-sm font-medium text-slate-800">{t('report.descriptionLabel')}</span>
          <textarea
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
            }}
            onBlur={() => {
              setTouched(true);
            }}
            rows={5}
            maxLength={2000}
            aria-invalid={invalid}
            className={cn(field, invalid && 'border-danger')}
          />
          {/* Health details are sensitive and we do not need them (§3.9). */}
          <span className="mt-1 block text-xs text-slate-500">{t('report.descriptionHint')}</span>
        </label>
        {invalid && (
          <p role="alert" className="mt-1 text-sm text-danger">
            {t('report.descriptionRequired')}
          </p>
        )}

        <label className="mt-5 block">
          <span className="text-sm font-medium text-slate-800">{t('report.emailLabel')}</span>
          <input
            type="email"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
            }}
            autoComplete="email"
            className={field}
          />
          <span className="mt-1 block text-xs text-slate-500">{t('report.emailHint')}</span>
        </label>

        {submit.isError && (
          <p
            role="alert"
            className="mt-4 rounded-lg bg-verdict-recalled-bg p-3 text-sm text-danger"
          >
            {t('report.error')}
          </p>
        )}

        <Button type="submit" size="lg" className="mt-6" disabled={submit.isPending}>
          {submit.isPending ? t('report.submitting') : t('report.submit')}
        </Button>
      </form>

      {/* We are not a regulator and must not look like one. */}
      <Card className="mt-8 border-verdict-no-alert-border bg-verdict-no-alert-bg">
        <CardTitle>{t('report.regulator.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-700">{t('report.regulator.body')}</p>
        <a
          href={PVPI_URL}
          target="_blank"
          rel="noreferrer noopener"
          className="mt-3 inline-flex items-center gap-1.5 text-sm text-info underline underline-offset-2 hover:no-underline"
        >
          <ExternalLink aria-hidden className="size-4" />
          {t('report.regulator.link')}
        </a>
      </Card>
    </div>
  );
}
