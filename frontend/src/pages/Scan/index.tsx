// P5 — Scan  ·  /scan  ← the core page
//
// Three input modes in one page. Guest access is intentional: the core flow is
// never gated behind signup (P1).
//
// Invariant I4: the camera and upload paths NEVER verify directly. They read the
// label, then hand off to P6 where the user confirms the text. Only the manual
// tab goes straight to verification, because there the user typed it themselves.
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import {
  Camera,
  Keyboard,
  Plus,
  RectangleHorizontal,
  ScanLine,
  SunMedium,
  Upload,
  WifiOff,
} from 'lucide-react';
import * as scanApi from '../../api/scan';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { CameraView } from '../../components/capture/CameraView';
import { UploadZone } from '../../components/capture/UploadZone';
import { useOffline } from '../../contexts/OfflineContext';
import { cn } from '../../lib/cn';
import type { ResizedImage } from '../../lib/imageResize';

type Tab = 'camera' | 'upload' | 'manual';

const TABS: { id: Tab; labelKey: string; icon: typeof Camera }[] = [
  { id: 'camera', labelKey: 'scan.tabs.camera', icon: Camera },
  { id: 'upload', labelKey: 'scan.tabs.upload', icon: Upload },
  { id: 'manual', labelKey: 'scan.tabs.manual', icon: Keyboard },
];

/** Ordered stages of the pipeline, for the progress display. */
const STAGES = ['preprocess', 'ocr', 'match'] as const;
type Stage = (typeof STAGES)[number];

/**
 * A real multi-second wait needs to feel accounted for, so we show named stages
 * rather than an indeterminate spinner (P5).
 *
 * These advance on a timer and stop at the last stage until the response lands.
 * That is an approximation, not instrumentation — when the backend can report
 * real stage transitions, drive this from those instead.
 */
function ProcessingPanel({ stage }: { stage: Stage }) {
  const { t } = useTranslation();
  const currentIndex = STAGES.indexOf(stage);

  return (
    <Card className="p-5 sm:p-6">
      <h2 className="font-semibold text-brand-900">{t('scan.processing.title')}</h2>
      <ol className="mt-4 space-y-3">
        {STAGES.map((item, index) => {
          const done = index < currentIndex;
          const active = index === currentIndex;
          return (
            <li key={item} className="flex items-center gap-3">
              <span
                className={cn(
                  'size-3 shrink-0 rounded-full',
                  done ? 'bg-brand-900' : active ? 'animate-pulse bg-brand-500' : 'bg-slate-300',
                )}
              />
              <span
                className={cn(
                  'text-sm',
                  done || active ? 'font-medium text-brand-900' : 'text-slate-500',
                )}
              >
                {t(`scan.processing.${item}`)}
              </span>
            </li>
          );
        })}
      </ol>
      <p className="mt-4 text-xs text-slate-500">{t('scan.processing.note')}</p>
    </Card>
  );
}

/** Manual entry. Batch number is the only required field (P5). */
/** What the manual form collects. Drug and manufacturer are optional, but when
 *  given they unlock the State B history zones, so they must not be dropped. */
export interface ManualFields {
  batchNumber: string;
  drugName?: string;
  manufacturer?: string;
}

function ManualEntry({
  onSubmit,
  busy,
}: {
  onSubmit: (fields: ManualFields) => void;
  busy: boolean;
}) {
  const { t } = useTranslation();
  const { isOnline } = useOffline();
  const [batch, setBatch] = useState('');
  const [drugName, setDrugName] = useState('');
  const [manufacturer, setManufacturer] = useState('');
  const [touched, setTouched] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const invalid = touched && batch.trim().length === 0;

  const field =
    'mt-1 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setTouched(true);
        if (batch.trim().length === 0) return;
        onSubmit({
          batchNumber: batch.trim(),
          ...(drugName.trim() ? { drugName: drugName.trim() } : {}),
          ...(manufacturer.trim() ? { manufacturer: manufacturer.trim() } : {}),
        });
      }}
    >
      {/* TODO: this tab is specified to work offline against the cached
          registry (§7). The IndexedDB cache is not built yet, so for now we say
          so plainly rather than failing silently. */}
      {!isOnline && (
        <p className="mb-4 flex items-start gap-2 rounded-lg border border-verdict-no-alert-border bg-verdict-no-alert-bg p-3 text-sm text-slate-800">
          <WifiOff aria-hidden className="mt-0.5 size-4 shrink-0 text-verdict-no-alert" />
          {t('scan.manual.offlineNote')}
        </p>
      )}

      <label className="block">
        <span className="text-sm font-medium text-slate-800">{t('scan.manual.batchLabel')}</span>
        <input
          ref={inputRef}
          value={batch}
          onChange={(event) => {
            setBatch(event.target.value);
          }}
          onBlur={() => {
            setTouched(true);
          }}
          // Batch numbers are alphanumeric; avoid autocorrect mangling them.
          autoCapitalize="characters"
          autoCorrect="off"
          spellCheck={false}
          aria-invalid={invalid}
          aria-describedby="batch-hint"
          className={cn(field, invalid && 'border-danger')}
        />
      </label>
      <p id="batch-hint" className="mt-1 text-xs text-slate-500">
        {t('scan.manual.batchHint')}
      </p>
      {invalid && (
        <p role="alert" className="mt-1 text-sm text-danger">
          {t('scan.manual.batchRequired')}
        </p>
      )}

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-sm font-medium text-slate-800">
            {t('scan.manual.drugLabel')}{' '}
            <span className="font-normal text-slate-500">({t('scan.manual.optional')})</span>
          </span>
          <input
            value={drugName}
            onChange={(event) => {
              setDrugName(event.target.value);
            }}
            className={field}
          />
        </label>

        <label className="block">
          <span className="text-sm font-medium text-slate-800">
            {t('scan.manual.manufacturerLabel')}{' '}
            <span className="font-normal text-slate-500">({t('scan.manual.optional')})</span>
          </span>
          <input
            value={manufacturer}
            onChange={(event) => {
              setManufacturer(event.target.value);
            }}
            className={field}
          />
        </label>
      </div>

      <Button type="submit" size="lg" className="mt-5 w-full sm:w-auto" disabled={busy}>
        {t('scan.manual.submit')}
      </Button>
    </form>
  );
}

export default function Scan() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>('camera');
  const [pendingPhoto, setPendingPhoto] = useState<ResizedImage | null>(null);
  const [stage, setStage] = useState<Stage>('preprocess');
  const submittedBlob = useRef<Blob | null>(null);

  // Release the preview URL when the pending photo is replaced or cleared.
  useEffect(() => {
    return () => {
      if (pendingPhoto) URL.revokeObjectURL(pendingPhoto.previewUrl);
    };
  }, [pendingPhoto]);

  const verifyManual = useMutation({
    // A typed batch number alone is /scan/manual, which skips the ML pipeline.
    // When the user also names the drug or manufacturer, those are confirmed
    // fields by definition, so /scan/verify is the right endpoint — and it is
    // what populates the State B manufacturer and drug history zones.
    mutationFn: (fields: ManualFields) =>
      fields.drugName || fields.manufacturer
        ? scanApi.verify(fields)
        : scanApi.manual(fields.batchNumber),
    onMutate: () => {
      setStage('preprocess');
    },
    onSuccess: (result) => {
      void navigate(`/scan/result/${result.id}`);
    },
  });

  const readImage = useMutation({
    mutationFn: async (images: ResizedImage[]) => {
      // Remember the first image so P6 can show what was read from.
      submittedBlob.current = images[0]?.blob ?? null;
      const form = new FormData();
      images.forEach((image, index) => {
        form.append('images', image.blob, `strip-${String(index)}.jpg`);
      });
      return scanApi.uploadImage(form);
    },
    onMutate: () => {
      setStage('preprocess');
    },
    onSuccess: (fields) => {
      // Invariant I4: hand off to confirmation, never straight to a verdict.
      // The Blob travels through history state; P6 makes its own object URL, so
      // there is no lifetime coupling to this page's preview.
      void navigate('/scan/confirm', {
        state: { fields, imageBlob: submittedBlob.current },
      });
    },
  });

  const busy = verifyManual.isPending || readImage.isPending;

  // Advance the displayed stage while a request is in flight. The reset lives in
  // each mutation's onMutate, so nothing sets state synchronously in an effect.
  useEffect(() => {
    if (!busy) return;
    const timers = [
      window.setTimeout(() => {
        setStage('ocr');
      }, 450),
      window.setTimeout(() => {
        setStage('match');
      }, 1100),
    ];
    return () => {
      timers.forEach(window.clearTimeout);
    };
  }, [busy]);

  const failed = verifyManual.isError || readImage.isError;

  // Two genuinely different recoveries. Retry re-sends exactly what failed, so a
  // transient network error costs the user nothing — the photo they already took
  // is reused. Start over clears the error and the pending photo for a fresh
  // capture. Neither reloads the page, which would discard both.
  const retryFailedCheck = () => {
    if (verifyManual.isError && verifyManual.variables) {
      verifyManual.mutate(verifyManual.variables);
    } else if (readImage.isError && readImage.variables) {
      readImage.mutate(readImage.variables);
    }
  };

  const startOver = () => {
    verifyManual.reset();
    readImage.reset();
    setPendingPhoto(null);
  };

  return (
    <div className="relative min-h-screen overflow-hidden bg-slate-50 px-4 py-6 sm:px-6 sm:py-8">
      <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute left-1/2 top-48 size-96 -translate-x-1/2 rounded-full bg-emerald-200/30 blur-3xl" />
        <div className="absolute right-8 top-32 text-emerald-900/[0.045]">
          <ScanLine className="size-32" strokeWidth={1} />
        </div>
        <div className="absolute bottom-32 left-4 text-emerald-900/[0.04]">
          <Plus className="size-24" strokeWidth={1} />
        </div>
      </div>
      <main className="relative mx-auto max-w-2xl">
        <header className="mb-6 text-center">
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-emerald-700">
            AushadhCheck
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-brand-900 sm:text-3xl">
            {t('scan.title')}
          </h1>
        </header>

        {busy ? (
          <div className="mt-6">
            <ProcessingPanel stage={stage} />
          </div>
        ) : (
          <>
            <div
              role="tablist"
              aria-label={t('scan.title')}
              className="mt-5 flex gap-1 rounded-2xl border border-slate-200 bg-white/70 p-1.5 shadow-[0_10px_30px_rgba(0,0,0,0.04)] backdrop-blur"
            >
              {TABS.map((item) => {
                const Icon = item.icon;
                const active = tab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => {
                      setTab(item.id);
                      setPendingPhoto(null);
                    }}
                    className={cn(
                      // min-h-11 keeps this at the 44px one-handed tap target the
                      // Button component enforces; these are raw buttons (§7).
                      'flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium transition',
                      'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900',
                      active
                        ? 'bg-emerald-100 text-emerald-950 shadow-sm'
                        : 'text-slate-600 hover:bg-slate-50 hover:text-brand-900',
                    )}
                  >
                    <Icon aria-hidden className="size-4" />
                    <span className="hidden sm:inline">{t(item.labelKey)}</span>
                  </button>
                );
              })}
            </div>

            {failed && (
              <div
                // A failed check must be announced, not just shown (§7 a11y).
                role="alert"
                className="mt-4 rounded-lg border border-verdict-recalled-border bg-verdict-recalled-bg p-4"
              >
                <p className="font-medium text-danger">{t('scan.error.failed')}</p>
                <p className="mt-2 text-sm text-slate-700">{t('scan.error.recoveryTip')}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" onClick={retryFailedCheck}>
                    {t('scan.error.retry')}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={startOver}>
                    {t('scan.error.startOver')}
                  </Button>
                </div>
              </div>
            )}

            <Card className="mt-5 rounded-[20px] border-slate-200/90 bg-white/90 p-5 shadow-[0_10px_30px_rgba(0,0,0,0.04)] backdrop-blur sm:p-6">
              {tab === 'camera' &&
                (pendingPhoto ? (
                  // Retake / use-photo confirmation before anything is sent.
                  <div>
                    <img
                      src={pendingPhoto.previewUrl}
                      alt=""
                      className="w-full rounded-xl border border-slate-200"
                    />
                    <p className="mt-3 font-medium text-brand-900">{t('scan.confirmStep.title')}</p>
                    <p className="mt-1 text-sm text-slate-600">{t('scan.confirmStep.body')}</p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button
                        onClick={() => {
                          readImage.mutate([pendingPhoto]);
                        }}
                      >
                        {t('scan.confirmStep.use')}
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setPendingPhoto(null);
                        }}
                      >
                        {t('scan.confirmStep.retake')}
                      </Button>
                    </div>
                  </div>
                ) : (
                  <CameraView
                    onCaptured={setPendingPhoto}
                    onFallback={() => {
                      setTab('upload');
                    }}
                  />
                ))}

              {tab === 'upload' && (
                <UploadZone
                  onSubmit={(images) => {
                    readImage.mutate(images);
                  }}
                />
              )}

              {tab === 'manual' && (
                <ManualEntry
                  busy={busy}
                  onSubmit={(fields) => {
                    verifyManual.mutate(fields);
                  }}
                />
              )}
            </Card>

            {/* Persistent tip strip (P5). */}
            <Card className="mt-6 rounded-[20px] border-emerald-100 bg-emerald-50/70 shadow-[0_10px_30px_rgba(0,0,0,0.04)]">
              <h2 className="text-sm font-semibold text-brand-900">{t('scan.tip.title')}</h2>
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                {[
                  {
                    icon: RectangleHorizontal,
                    key: 'flat',
                    title: 'Lay strip flat',
                    body: 'Keep the medicine strip level.',
                  },
                  {
                    icon: ScanLine,
                    key: 'frame',
                    title: 'Fill the guide',
                    body: 'Include the batch and expiry panel.',
                  },
                  {
                    icon: SunMedium,
                    key: 'light',
                    title: 'Avoid direct light',
                    body: 'Reduce glare on the foil.',
                  },
                ].map(({ icon: Icon, key, title, body }) => (
                  <div
                    key={key}
                    className="rounded-2xl border border-white/80 bg-white/75 p-4 shadow-sm"
                  >
                    <Icon aria-hidden className="mb-3 size-5 text-emerald-700" />
                    <p className="text-xs font-semibold text-slate-800">
                      {t(`scan.tip.${key}.title`, { defaultValue: title })}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-slate-600">
                      {t(`scan.tip.${key}.body`, { defaultValue: body })}
                    </p>
                  </div>
                ))}
              </div>
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
