import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Camera, Flashlight, FlashlightOff } from 'lucide-react';
import { Button } from '../ui/Button';
import { OverlayGuide } from './OverlayGuide';
import { QualityGate } from './QualityGate';
import { useCamera } from '../../hooks/useCamera';
import { useQualityGate } from '../../hooks/useQualityGate';
import { captureFrame } from '../../lib/imageResize';
import type { ResizedImage } from '../../lib/imageResize';

/**
 * Live capture (P5 camera tab).
 *
 * Every failure path has a way forward — permission denied, no camera, or an
 * insecure context all offer upload and manual entry rather than dead-ending.
 * Camera failure is a demo-day risk in the risk register, so it degrades
 * deliberately (§7 fallback chain).
 */
export function CameraView({
  onCaptured,
  onFallback,
}: {
  onCaptured: (image: ResizedImage) => void;
  onFallback: () => void;
}) {
  const { t } = useTranslation();
  const { videoRef, state, start, torchSupported, torchOn, toggleTorch } = useCamera();
  const { issue, ready } = useQualityGate(videoRef, state === 'live');

  useEffect(() => {
    void start();
  }, [start]);

  const handleCapture = async () => {
    const video = videoRef.current;
    if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;

    // A quality sample can enable the button just before the browser presents
    // the next camera frame. Wait for that frame so canvas never encodes a
    // stale or zero-sized video image on mobile browsers.
    if ('requestVideoFrameCallback' in video) {
      await new Promise<void>((resolve) => {
        video.requestVideoFrameCallback(() => {
          resolve();
        });
      });
    }

    onCaptured(await captureFrame(video));
  };

  if (
    state === 'denied' ||
    state === 'unavailable' ||
    state === 'unsupported' ||
    state === 'error'
  ) {
    const messageKey =
      state === 'denied'
        ? 'scan.camera.denied'
        : state === 'unavailable'
          ? 'scan.camera.unavailable'
          : state === 'unsupported'
            ? 'scan.camera.unsupported'
            : 'scan.camera.error';

    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
        <Camera aria-hidden className="mx-auto size-8 text-slate-400" />
        <p className="mt-3 text-sm text-slate-700">{t(messageKey)}</p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Button onClick={onFallback}>{t('scan.camera.useUpload')}</Button>
          <Link to="/camera-unsupported">
            <Button variant="ghost">{t('scan.camera.moreOptions')}</Button>
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="relative overflow-hidden rounded-xl bg-black">
        <video
          ref={videoRef}
          playsInline
          muted
          // Mirroring is wrong for reading text off a strip.
          className="aspect-[3/4] w-full object-cover sm:aspect-video"
        />

        <OverlayGuide />

        <div className="absolute inset-x-0 top-4 flex justify-center">
          <QualityGate issue={issue} ready={ready} />
        </div>

        {torchSupported && (
          <button
            type="button"
            onClick={() => void toggleTorch()}
            aria-pressed={torchOn}
            aria-label={t('scan.camera.torch')}
            className="absolute bottom-5 left-5 rounded-full bg-black/60 p-3 text-white backdrop-blur transition hover:bg-black/75 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            {torchOn ? (
              <Flashlight aria-hidden className="size-5" />
            ) : (
              <FlashlightOff aria-hidden className="size-5" />
            )}
          </button>
        )}

        <div className="absolute inset-x-0 bottom-4 flex justify-center">
          <button
            type="button"
            // Disabled until the frame is actually usable (§7 quality gate).
            disabled={!ready}
            onClick={() => void handleCapture()}
            aria-label={t('scan.camera.capture')}
            className="size-16 rounded-full border-4 border-white bg-white/95 shadow-lg transition disabled:cursor-not-allowed disabled:border-white/40 disabled:bg-white/30 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white"
          />
        </div>
      </div>

      <p className="mt-3 text-center text-sm text-slate-600">
        {ready ? t('scan.camera.readyHint') : t('scan.camera.framingHint')}
      </p>
    </div>
  );
}
