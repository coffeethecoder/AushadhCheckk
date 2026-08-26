// P6 — OCR Confirmation  ·  /scan/confirm
//
// Invariant I4: the user is the final authority on what the label says. We never
// verify against unconfirmed machine-read text, so this screen is mandatory in
// the image flow — it cannot be skipped or auto-submitted.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { AlertTriangle, Camera } from 'lucide-react';
import * as scanApi from '../../api/scan';
import type { ExtractedFields, TextRegion } from '../../api/scan';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { cn } from '../../lib/cn';

/** Below this, a field is flagged for the user to check. */
const LOW_CONFIDENCE = 0.85;

/** Order matters: batch number is the only field that must be right. */
const FIELDS = ['batchNumber', 'drugName', 'manufacturer', 'mfgDate', 'expDate'] as const;
type FieldName = (typeof FIELDS)[number];

interface ConfirmState {
  fields?: ExtractedFields;
  /** The captured photo. Passed as a Blob so this page owns its own object URL. */
  imageBlob?: Blob;
}

function RegionOverlay({ region }: { region: TextRegion }) {
  return (
    <span
      aria-hidden
      className="pointer-events-none absolute rounded border-2 border-brand-500 bg-brand-500/15 transition-all"
      style={{
        left: `${String(region.x * 100)}%`,
        top: `${String(region.y * 100)}%`,
        width: `${String(region.width * 100)}%`,
        height: `${String(region.height * 100)}%`,
      }}
    />
  );
}

export default function ScanConfirm() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state ?? {}) as ConfirmState;
  const extracted = state.fields;

  const [values, setValues] = useState<Record<FieldName, string>>(() => ({
    batchNumber: extracted?.batchNumber ?? '',
    drugName: extracted?.drugName ?? '',
    manufacturer: extracted?.manufacturer ?? '',
    mfgDate: extracted?.mfgDate ?? '',
    expDate: extracted?.expDate ?? '',
  }));
  const [focused, setFocused] = useState<FieldName | null>(null);
  const [touched, setTouched] = useState(false);
  const firstLowRef = useRef<HTMLInputElement | null>(null);

  // The blob arrives through navigation state; this page owns the object URL so
  // there is no lifetime coupling back to the scan page.
  const imageUrl = useMemo(() => {
    if (state.imageBlob) return URL.createObjectURL(state.imageBlob);
    return extracted?.imageUrl ?? null;
  }, [state.imageBlob, extracted?.imageUrl]);

  useEffect(() => {
    return () => {
      if (state.imageBlob && imageUrl) URL.revokeObjectURL(imageUrl);
    };
  }, [state.imageBlob, imageUrl]);

  // Low-confidence fields are focused first — that is where a misread most
  // likely is, and it is what the user is here to fix.
  //
  // preventScroll matters: the weakest field is often near the bottom, and
  // scrolling to it on load throws the user past the heading and the photo they
  // are supposed to be checking against.
  useEffect(() => {
    firstLowRef.current?.focus({ preventScroll: true });
  }, []);

  const verify = useMutation({
    mutationFn: () =>
      scanApi.verify({
        ...(extracted?.scanId ? { scanId: extracted.scanId } : {}),
        batchNumber: values.batchNumber.trim(),
        ...(values.drugName.trim() ? { drugName: values.drugName.trim() } : {}),
        ...(values.manufacturer.trim() ? { manufacturer: values.manufacturer.trim() } : {}),
        ...(values.mfgDate.trim() ? { mfgDate: values.mfgDate.trim() } : {}),
        ...(values.expDate.trim() ? { expDate: values.expDate.trim() } : {}),
        // What OCR actually read, carried through for the Zone 4 packaging
        // checks. The user's corrections are compared against it — they do not
        // replace it (Invariant I5: observations about what was printed).
        ...(extracted?.rawText?.length ? { rawText: extracted.rawText } : {}),
        // Measurements from the photo, passed through untouched. The photo
        // itself does not survive this step, so this is the only way the
        // Zone 4 image checks can run at verify time.
        ...(extracted?.packagingEvidence ? { packagingEvidence: extracted.packagingEvidence } : {}),
      }),
    onSuccess: (result) => {
      void navigate(`/scan/result/${result.id}`);
    },
  });

  // Arrived directly, or refreshed — there is nothing to confirm.
  if (!extracted) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12 sm:px-6">
        <Card>
          <CardTitle>{t('confirm.missing.title')}</CardTitle>
          <p className="mt-2 text-sm text-slate-600">{t('confirm.missing.body')}</p>
          <Link to="/scan" className="mt-4 inline-block">
            <Button>{t('confirm.missing.cta')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  const lowFields = FIELDS.filter((name) => {
    const score = extracted.confidence[name];
    return score !== undefined && score < LOW_CONFIDENCE;
  });
  const firstLow = lowFields[0] ?? 'batchNumber';
  const invalid = touched && values.batchNumber.trim().length === 0;
  const activeRegion = focused ? extracted.regions?.[focused] : undefined;

  return (
    <div className="mx-auto max-w-3xl px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('confirm.title')}</h1>
      <p className="mt-2 max-w-prose text-sm text-slate-600">{t('confirm.lead')}</p>

      <div className="mt-6 grid gap-6 md:grid-cols-2">
        {imageUrl && (
          <div className="md:sticky md:top-24 md:self-start">
            <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-900">
              <img src={imageUrl} alt={t('confirm.imageAlt')} className="w-full" />
              {/* Focusing a field highlights where it was read from. */}
              {activeRegion && <RegionOverlay region={activeRegion} />}
            </div>
            {focused && !activeRegion && (
              <p className="mt-2 text-xs text-slate-500">{t('confirm.noRegions')}</p>
            )}
          </div>
        )}

        <form
          className={imageUrl ? '' : 'md:col-span-2'}
          onSubmit={(event) => {
            event.preventDefault();
            setTouched(true);
            if (values.batchNumber.trim().length === 0) return;
            verify.mutate();
          }}
        >
          {lowFields.length > 0 && (
            <p className="mb-4 flex items-start gap-2 rounded-lg border border-verdict-no-alert-border bg-verdict-no-alert-bg p-3 text-sm text-slate-800">
              <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-verdict-no-alert" />
              {t('confirm.lowConfidence')}
            </p>
          )}

          <div className="space-y-4">
            {FIELDS.map((name) => {
              const score = extracted.confidence[name];
              const low = score !== undefined && score < LOW_CONFIDENCE;
              const isBatch = name === 'batchNumber';

              return (
                <label key={name} className="block">
                  <span className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="text-sm font-medium text-slate-800">
                      {t(`confirm.fields.${name}`)}
                    </span>
                    {score !== undefined && (
                      <span
                        className={cn(
                          'text-xs',
                          low ? 'font-medium text-verdict-no-alert' : 'text-slate-500',
                        )}
                      >
                        {t('confirm.confidenceLabel', { percent: Math.round(score * 100) })}
                      </span>
                    )}
                  </span>

                  <input
                    ref={name === firstLow ? firstLowRef : undefined}
                    value={values[name]}
                    onChange={(event) => {
                      setValues((current) => ({ ...current, [name]: event.target.value }));
                    }}
                    onFocus={() => {
                      setFocused(name);
                    }}
                    onBlur={() => {
                      if (isBatch) setTouched(true);
                    }}
                    // Batch numbers are alphanumeric codes; autocorrect mangles them.
                    autoCapitalize={isBatch ? 'characters' : 'sentences'}
                    autoCorrect="off"
                    spellCheck={false}
                    aria-invalid={isBatch && invalid}
                    className={cn(
                      'mt-1 w-full rounded-lg border px-3 py-2.5 text-base text-slate-900',
                      'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900',
                      isBatch && invalid
                        ? 'border-danger'
                        : low
                          ? 'border-verdict-no-alert'
                          : 'border-slate-300',
                    )}
                  />
                </label>
              );
            })}
          </div>

          <p className="mt-3 text-xs text-slate-500">{t('confirm.required')}</p>
          {invalid && (
            <p role="alert" className="mt-1 text-sm text-danger">
              {t('confirm.batchRequired')}
            </p>
          )}

          {verify.isError && (
            <p
              role="alert"
              className="mt-4 rounded-lg bg-verdict-recalled-bg p-3 text-sm text-danger"
            >
              {t('confirm.error')}
            </p>
          )}

          <div className="mt-6 flex flex-wrap gap-2">
            <Button type="submit" size="lg" disabled={verify.isPending}>
              {t('confirm.submit')}
            </Button>
            <Link to="/scan">
              <Button type="button" variant="secondary" size="lg">
                <Camera aria-hidden className="size-4" />
                {t('confirm.retake')}
              </Button>
            </Link>
          </div>
        </form>
      </div>
    </div>
  );
}
