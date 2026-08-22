import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ImagePlus, Trash2, Upload } from 'lucide-react';
import { Button } from '../ui/Button';
import { cn } from '../../lib/cn';
import { MAX_UPLOAD_BYTES, resizeFile, validateFile } from '../../lib/imageResize';
import type { ResizedImage } from '../../lib/imageResize';

/**
 * Upload tab (P5). Drag-and-drop plus a file picker, with front/back support.
 *
 * Validation here is a UX affordance only. The server validates by magic bytes,
 * re-encodes, and strips EXIF regardless of what the client sends — a browser
 * check stops honest mistakes, not hostile uploads (CLAUDE.md §3.4).
 */
interface Selected {
  id: string;
  name: string;
  image: ResizedImage;
}

/** Front and back of a strip. */
const MAX_IMAGES = 2;

export function UploadZone({ onSubmit }: { onSubmit: (images: ResizedImage[]) => void }) {
  const { t } = useTranslation();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [selected, setSelected] = useState<Selected[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);

  // Object URLs leak until revoked.
  useEffect(() => {
    return () => {
      selected.forEach((item) => {
        URL.revokeObjectURL(item.image.previewUrl);
      });
    };
  }, [selected]);

  const addFiles = useCallback(
    async (files: FileList | null) => {
      if (!files || files.length === 0) return;
      setError(null);
      setBusy(true);

      const accepted: Selected[] = [];
      for (const file of Array.from(files).slice(0, MAX_IMAGES)) {
        const rejection = validateFile(file);
        if (rejection === 'type') {
          setError(t('scan.upload.errorType'));
          continue;
        }
        if (rejection === 'size') {
          setError(t('scan.upload.errorSize', { mb: Math.round(MAX_UPLOAD_BYTES / 1024 / 1024) }));
          continue;
        }
        try {
          accepted.push({
            id: `${file.name}-${String(file.lastModified)}`,
            name: file.name,
            // Downscale before upload: saves the user's data and the pipeline's
            // time (§7).
            image: await resizeFile(file),
          });
        } catch {
          setError(t('scan.upload.errorDecode'));
        }
      }

      setSelected((current) => [...current, ...accepted].slice(0, MAX_IMAGES));
      setBusy(false);
    },
    [t],
  );

  const remove = (id: string) => {
    setSelected((current) => {
      current
        .filter((item) => item.id === id)
        .forEach((item) => {
          URL.revokeObjectURL(item.image.previewUrl);
        });
      return current.filter((item) => item.id !== id);
    });
  };

  return (
    <div>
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
          void addFiles(event.dataTransfer.files);
        }}
        className={cn(
          'rounded-xl border-2 border-dashed p-8 text-center transition',
          dragging ? 'border-brand-500 bg-brand-50' : 'border-slate-300 bg-white',
        )}
      >
        <Upload aria-hidden className="mx-auto size-8 text-slate-400" />
        <p className="mt-3 text-sm text-slate-700">{t('scan.upload.prompt')}</p>
        <p className="mt-1 text-xs text-slate-500">{t('scan.upload.formats')}</p>

        <Button
          variant="secondary"
          className="mt-4"
          disabled={busy || selected.length >= MAX_IMAGES}
          onClick={() => inputRef.current?.click()}
        >
          <ImagePlus aria-hidden className="size-4" />
          {t('scan.upload.choose')}
        </Button>

        <input
          ref={inputRef}
          type="file"
          // `capture` makes a phone offer the camera directly — the second rung
          // of the fallback chain when getUserMedia is unavailable (§7).
          accept="image/jpeg,image/png,image/webp,image/heic"
          capture="environment"
          multiple
          className="sr-only"
          onChange={(event) => {
            void addFiles(event.target.files);
            event.target.value = '';
          }}
        />
      </div>

      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      {selected.length > 0 && (
        <>
          <ul className="mt-4 grid grid-cols-2 gap-3">
            {selected.map((item) => (
              <li key={item.id} className="relative">
                <img
                  src={item.image.previewUrl}
                  alt={item.name}
                  className="aspect-[4/3] w-full rounded-lg border border-slate-200 object-cover"
                />
                <button
                  type="button"
                  onClick={() => {
                    remove(item.id);
                  }}
                  aria-label={t('scan.upload.remove')}
                  className="absolute right-2 top-2 rounded-full bg-black/70 p-1.5 text-white transition hover:bg-black/85 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                >
                  <Trash2 aria-hidden className="size-4" />
                </button>
              </li>
            ))}
          </ul>

          <Button
            size="lg"
            className="mt-4 w-full sm:w-auto"
            disabled={busy}
            onClick={() => {
              onSubmit(selected.map((item) => item.image));
            }}
          >
            {t('scan.upload.submit')}
          </Button>
        </>
      )}
    </div>
  );
}
