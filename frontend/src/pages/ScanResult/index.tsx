// P7 — Verification Result  ·  /scan/result/:id
//
// Three visually distinct states. The design must make them impossible to
// confuse (§8). State B carries the most weight: most real scans land there,
// so it is six zones of context rather than one line of nothing. See
// docs/Round2_Response.md — that wording is deliberate.
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import * as scanApi from '../../api/scan';
import { useAuth } from '../../contexts/AuthContext';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { VerdictBanner, VerdictMeta } from '../../components/result/VerdictBanner';
import { ManufacturerProfile } from '../../components/result/ManufacturerProfile';
import { DrugHistory } from '../../components/result/DrugHistory';
import { PackagingChecks } from '../../components/result/PackagingChecks';
import { MonitoringCard } from '../../components/result/MonitoringCard';
import { LimitsPanel } from '../../components/result/LimitsPanel';
import { formatCount, formatDate } from '../../lib/format';
import type { VerificationResult } from '../../api/types';

function FieldRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-0.5 py-2 sm:grid-cols-[11rem_1fr] sm:gap-3">
      <dt className="text-sm text-slate-500">{label}</dt>
      <dd className="text-sm font-medium text-slate-900">{value}</dd>
    </div>
  );
}

/** State A — a published CDSCO alert matched this batch. */
function StateA({ result }: { result: VerificationResult }) {
  const { t } = useTranslation();
  const record = result.matchedRecord;

  return (
    <>
      <VerdictBanner
        verdict="recalled"
        title={t('result.stateA.title')}
        emphasis={t('result.stateA.lead')}
      />

      {record && (
        <Card>
          <CardTitle>{record.drugName}</CardTitle>
          <dl className="mt-3 divide-y divide-slate-100">
            <FieldRow label={t('result.common.batch')} value={record.batchNumber} />
            <FieldRow label={t('result.common.manufacturer')} value={record.manufacturer} />
            <FieldRow label={t('result.stateA.reasonLabel')} value={record.nsqReason} />
            {result.plainLanguageReason && (
              <FieldRow label={t('result.stateA.plainLabel')} value={result.plainLanguageReason} />
            )}
            {record.testingLab && (
              <FieldRow label={t('result.stateA.labLabel')} value={record.testingLab} />
            )}
            <FieldRow
              label={t('result.stateA.publishedLabel')}
              value={formatDate(record.alertPublishedAt)}
            />
          </dl>

          {/* Invariant I7: verifiable, not asserted. The link renders only when
              we actually hold a document URL — an anchor with no href, or a
              "page" with no number, asserts a citation we cannot honour. */}
          {record.source.pdfUrl ? (
            <a
              href={record.source.pdfUrl}
              target="_blank"
              rel="noreferrer noopener"
              className="mt-4 inline-flex items-center gap-1.5 text-sm text-info underline underline-offset-2 hover:no-underline"
            >
              <ExternalLink aria-hidden className="size-4" />
              {record.source.pageNumber !== null
                ? t('result.common.viewSource', { page: record.source.pageNumber })
                : t('result.common.viewSourceNoPage')}
            </a>
          ) : (
            <p className="mt-4 text-sm text-slate-600">{t('result.common.sourceUnavailable')}</p>
          )}
        </Card>
      )}

      {/* Explains the regulatory finding and directs to a professional.
          Never advises whether to take or substitute a medicine (I6). */}
      <Card className="border-verdict-recalled-border bg-verdict-recalled-bg">
        <CardTitle>{t('result.stateA.guidanceTitle')}</CardTitle>
        <ul className="mt-3 space-y-1.5 text-sm text-slate-800">
          <li>{t('result.stateA.guidanceStop')}</li>
          <li>{t('result.stateA.guidanceAsk')}</li>
          <li>{t('result.stateA.guidanceReturn')}</li>
        </ul>

        {/* Wording is deliberate: a problem with OUR record, not a filing with a
            regulator. The report page links out to PvPI for that. */}
        <Link
          to={`/report?kind=registry_data_error&batch=${encodeURIComponent(result.batchNumber)}&scan=${encodeURIComponent(result.id)}`}
          className="mt-4 inline-block"
        >
          <Button variant="secondary" size="sm">
            {t('report.entry.stateA')}
          </Button>
        </Link>
      </Card>
    </>
  );
}

/** State B — no published alert. The information-dense path (six zones). */
function StateB({
  result,
  onEnroll,
  isEnrolling,
}: {
  result: VerificationResult;
  onEnroll: () => void;
  isEnrolling: boolean;
}) {
  const { t } = useTranslation();
  const coverage = result.coverage;

  return (
    <>
      {/* Zone 1 */}
      <VerdictBanner
        verdict="no_alert_on_record"
        title={t('result.stateB.title')}
        emphasis={t('result.stateB.notCertification')}
        body={t('result.stateB.body', { date: formatDate(result.registryUpdatedAt) })}
        // The number matters: "we found nothing" reads as failure, "we checked
        // 14,320 records" reads as a completed search.
        checkedLine={
          coverage
            ? t('result.stateB.checked', {
                batch: result.batchNumber,
                records: formatCount(coverage.totalBatchRecords),
                alerts: formatCount(coverage.totalAlertsIngested),
              })
            : undefined
        }
      />

      {/* Zone 2 */}
      <ManufacturerProfile profile={result.manufacturerProfile} />

      {/* Zone 3 */}
      <DrugHistory profile={result.drugProfile} />

      {/* Zone 4 */}
      <PackagingChecks analysis={result.packaging} />

      {/* Zone 5 */}
      <MonitoringCard
        batchNumber={result.batchNumber}
        enrolled={result.monitoring.enrolled}
        monitoredBatchCount={result.monitoring.monitoredBatchCount}
        onEnroll={onEnroll}
        isEnrolling={isEnrolling}
      />

      {/* Zone 6 */}
      <LimitsPanel />
    </>
  );
}

/** State C — the batch could not be matched or parsed. */
function StateC({ result }: { result: VerificationResult }) {
  const { t } = useTranslation();

  return (
    <>
      <VerdictBanner
        verdict="not_in_registry"
        title={t('result.stateC.title')}
        body={t('result.stateC.body')}
      />

      <Card>
        <CardTitle>{t('result.stateC.reasonsTitle')}</CardTitle>
        <ul className="mt-3 space-y-1.5 text-sm text-slate-700">
          <li>{t('result.stateC.reason1')}</li>
          <li>{t('result.stateC.reason2')}</li>
          <li>{t('result.stateC.reason3')}</li>
        </ul>

        <div className="mt-5 flex flex-wrap gap-2">
          <Link to="/scan">
            <Button>{t('result.stateC.retry')}</Button>
          </Link>
          <Link to="/scan">
            <Button variant="secondary">{t('result.stateC.manual')}</Button>
          </Link>
          <Link to={`/registry?q=${encodeURIComponent(result.batchNumber)}`}>
            <Button variant="ghost">{t('result.stateC.search')}</Button>
          </Link>
        </div>

        <Link
          to={`/report?kind=registry_data_error&batch=${encodeURIComponent(result.batchNumber)}&scan=${encodeURIComponent(result.id)}`}
          className="mt-4 inline-block text-sm text-info underline underline-offset-2 hover:no-underline"
        >
          {t('report.entry.stateC')}
        </Link>
      </Card>

      <LimitsPanel />
    </>
  );
}

export default function ScanResult() {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { status } = useAuth();

  const { data, isPending, isError } = useQuery({
    queryKey: ['scan', id],
    queryFn: () => scanApi.getScan(id ?? ''),
    enabled: Boolean(id),
  });

  // Zone 5 is the backward-channel on-ramp and the highest-value conversion
  // moment in the app. For a guest the batch cannot be attached to a person, so
  // the CTA routes to signup carrying the intent; for a signed-in user
  // enrollment is a direct call and the card then confirms it.
  const enroll = useMutation({
    mutationFn: () => scanApi.enrollMonitoring(id ?? ''),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['scan', id] }),
  });

  const handleEnroll = () => {
    if (status !== 'authenticated') {
      void navigate('/register', { state: { monitorScanId: id } });
      return;
    }
    enroll.mutate();
  };

  if (isPending) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-8 sm:px-6" role="status">
        {/* Skeletons, never a bare spinner on the result page (§7). */}
        <div className="h-28 animate-pulse rounded-xl bg-slate-200" />
        <div className="h-40 animate-pulse rounded-xl bg-slate-100" />
        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <Card>
          <CardTitle>{t('common.errorTitle')}</CardTitle>
          <p className="mt-2 text-sm text-slate-600">{t('common.unreachable')}</p>
          <Link to="/scan" className="mt-4 inline-block">
            <Button variant="secondary">{t('result.common.scanAnother')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-6 sm:px-6 sm:py-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Badge tone={data.verdict}>{t(`verdict.${data.verdict}`)}</Badge>
        <VerdictMeta
          latencyMs={data.latencyMs}
          registryUpdatedAt={data.registryUpdatedAt}
          formatDate={formatDate}
        />
      </div>

      {data.verdict === 'recalled' && <StateA result={data} />}
      {data.verdict === 'no_alert_on_record' && (
        <StateB result={data} onEnroll={handleEnroll} isEnrolling={enroll.isPending} />
      )}
      {data.verdict === 'not_in_registry' && <StateC result={data} />}

      <div className="pt-2">
        <Link to="/scan">
          <Button variant="secondary">{t('result.common.scanAnother')}</Button>
        </Link>
      </div>
    </div>
  );
}
