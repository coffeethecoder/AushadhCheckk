// P10 — Batch Record Detail  ·  /batch/:id
//
// Public and shareable: this page is a citable artefact. Someone should be able
// to send this link to a colleague, or cite it in an inspection record, and the
// recipient should be able to check our claim against the government document
// without an account.
//
// Provenance is therefore the point of the page, not a footnote (Invariant I7).
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Check, ExternalLink, Link2 } from 'lucide-react';
import * as registryApi from '../../api/registry';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { formatDate } from '../../lib/format';

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-0.5 py-2.5 sm:grid-cols-[13rem_1fr] sm:gap-3">
      <dt className="text-sm text-slate-500">{label}</dt>
      <dd className="text-sm font-medium wrap-break-words text-slate-900">{value}</dd>
    </div>
  );
}

function ShareButton() {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  return (
    <Button
      variant="secondary"
      size="sm"
      onClick={() => {
        void navigator.clipboard
          ?.writeText(window.location.href)
          .then(() => {
            setCopied(true);
            window.setTimeout(() => {
              setCopied(false);
            }, 1500);
          })
          .catch(() => undefined);
      }}
    >
      {copied ? <Check aria-hidden className="size-4" /> : <Link2 aria-hidden className="size-4" />}
      {copied ? t('batch.share.copied') : t('batch.share.copy')}
    </Button>
  );
}

export default function BatchDetail() {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();

  const record = useQuery({
    queryKey: ['batch', id],
    queryFn: () => registryApi.get(id ?? ''),
    enabled: Boolean(id),
  });

  // Other alerts from the same manufacturer. Reuses the search endpoint rather
  // than adding a bespoke one.
  const manufacturer = record.data?.manufacturer;
  const related = useQuery({
    queryKey: ['batch', 'related', manufacturer],
    queryFn: () => registryApi.search({ manufacturer: manufacturer ?? '', limit: 6 }),
    enabled: Boolean(manufacturer),
  });

  if (record.isPending) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-8 sm:px-6" role="status">
        <div className="h-8 w-2/3 animate-pulse rounded bg-slate-200" />
        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
        <div className="h-40 animate-pulse rounded-xl bg-slate-100" />
      </div>
    );
  }

  if (record.isError || !record.data) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12 sm:px-6">
        <Card>
          <CardTitle>{t('batch.notFound.title')}</CardTitle>
          <p className="mt-2 text-sm text-slate-600">{t('batch.notFound.body')}</p>
          <Link to="/registry" className="mt-4 inline-block">
            <Button>{t('batch.notFound.cta')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  const data = record.data;
  const others = (related.data?.results ?? []).filter((row) => row.id !== data.id);

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-6 sm:px-6 sm:py-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
            {t('batch.title')}
          </p>
          <h1 className="mt-1 text-xl font-semibold text-brand-900">{data.drugName}</h1>
          <p className="mt-1 text-sm text-slate-600">
            {t('batch.record.batch')} {data.batchNumber}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {/* Every record on this page IS a published alert, so the tone is
              fixed. This is not a verdict about a user's medicine — that is
              P7's job — it is a statement about the record. */}
          <Badge tone="recalled">{t('batch.alertBadge')}</Badge>
          <ShareButton />
        </div>
      </div>

      <Card>
        <CardTitle>{t('batch.record.title')}</CardTitle>
        <dl className="mt-3 divide-y divide-slate-100">
          <Row label={t('batch.record.drug')} value={data.drugName} />
          <Row label={t('batch.record.batch')} value={data.batchNumber} />
          <Row label={t('batch.record.manufacturer')} value={data.manufacturer} />
          {data.labelClaim && <Row label={t('batch.record.labelClaim')} value={data.labelClaim} />}
          <Row label={t('batch.record.reason')} value={data.nsqReason} />
          {data.testingLab && <Row label={t('batch.record.lab')} value={data.testingLab} />}
          <Row label={t('batch.record.published')} value={formatDate(data.alertPublishedAt)} />
        </dl>
      </Card>

      {/* Invariant I7. Without this the page is an assertion; with it, it is
          evidence someone else can check. */}
      <Card>
        <CardTitle>{t('batch.provenance.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-600">{t('batch.provenance.lead')}</p>

        {data.source.pdfUrl ? (
          <a
            href={data.source.pdfUrl}
            target="_blank"
            rel="noreferrer noopener"
            className="mt-4 inline-flex items-center gap-1.5 text-sm text-info underline underline-offset-2 hover:no-underline"
          >
            <ExternalLink aria-hidden className="size-4" />
            {data.source.pageNumber !== null
              ? t('batch.provenance.sourceLink', { page: data.source.pageNumber })
              : t('batch.provenance.sourceLinkNoPage')}
          </a>
        ) : (
          // No document URL in the feed. Say so plainly — the checksum below is
          // still a real, checkable identifier for what we ingested.
          <p className="mt-4 max-w-prose text-sm text-slate-600">
            {t('batch.provenance.sourceUnavailable')}
          </p>
        )}

        <dl className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
          <Row label={t('batch.provenance.ingested')} value={formatDate(data.source.ingestedAt)} />
          <Row
            label={t('batch.provenance.method')}
            value={
              data.source.extractionMethod === 'llm_fallback'
                ? t('batch.provenance.methodLlm')
                : t('batch.provenance.methodDeterministic')
            }
          />
          {data.source.checksum && (
            <Row label={t('batch.provenance.checksum')} value={data.source.checksum} />
          )}
        </dl>

        {data.adminVerified && (
          <p className="mt-4 flex items-center gap-2 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
            <Check aria-hidden className="size-4 shrink-0 text-slate-500" />
            {t('batch.provenance.reviewed')}
          </p>
        )}
      </Card>

      <Card flush>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-5">
          <CardTitle>{t('batch.related.title')}</CardTitle>
          <Link
            to={`/registry?manufacturer=${encodeURIComponent(data.manufacturer)}`}
            className="text-sm text-info underline underline-offset-2 hover:no-underline"
          >
            {t('batch.related.viewAll')}
          </Link>
        </div>

        {related.isPending && (
          <ul className="divide-y divide-slate-100">
            {[0, 1].map((row) => (
              <li key={row} className="p-4">
                <span className="block h-4 w-1/2 animate-pulse rounded bg-slate-200" />
              </li>
            ))}
          </ul>
        )}

        {related.data && others.length === 0 && (
          <p className="p-5 text-sm text-slate-600">{t('batch.related.empty')}</p>
        )}

        {others.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {others.map((row) => (
              <li key={row.id}>
                <Link
                  to={`/batch/${row.id}`}
                  className="flex flex-wrap items-baseline justify-between gap-2 p-4 transition hover:bg-slate-50"
                >
                  <span className="font-medium text-brand-900">{row.drugName}</span>
                  <span className="text-sm text-slate-600">
                    {row.batchNumber} · {row.nsqReason}
                  </span>
                  <span className="text-sm text-slate-500">{formatDate(row.alertPublishedAt)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* The highest-value report path: a pharmacist spotting a misparsed
          record feeds straight back into the ingestion review queue. */}
      <Link
        to={`/report?kind=registry_data_error&record=${encodeURIComponent(data.id)}&batch=${encodeURIComponent(data.batchNumber)}`}
        className="inline-block text-sm text-info underline underline-offset-2 hover:no-underline"
      >
        {t('batch.reportLink')}
      </Link>
    </div>
  );
}
