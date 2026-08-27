/**
 * Client-side downscale before upload (§7).
 *
 * Sending a 12-megapixel phone photo wastes the user's data and the ML
 * pipeline's time; 1600px on the long edge is plenty for OCR of a batch number.
 *
 * This is a UX and bandwidth measure only. The server still validates by magic
 * bytes, re-encodes, and strips EXIF regardless of what we send — a client
 * cannot be trusted to have done any of it (CLAUDE.md §3.4).
 */

export const MAX_LONG_EDGE = 1600;
export const JPEG_QUALITY = 0.85;

/** Formats the server accepts. Checked here for UX; enforced there for real. */
export const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/heic'] as const;
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export interface ResizedImage {
  blob: Blob;
  /** Object URL for previewing. Caller must revokeObjectURL when done. */
  previewUrl: string;
  width: number;
  height: number;
}

function scaledSize(width: number, height: number): { width: number; height: number } {
  const longEdge = Math.max(width, height);
  if (longEdge <= MAX_LONG_EDGE) return { width, height };
  const ratio = MAX_LONG_EDGE / longEdge;
  return { width: Math.round(width * ratio), height: Math.round(height * ratio) };
}

async function drawToBlob(
  source: CanvasImageSource,
  sourceWidth: number,
  sourceHeight: number,
): Promise<ResizedImage> {
  if (sourceWidth <= 0 || sourceHeight <= 0) {
    throw new Error('Image dimensions are not available');
  }

  const target = scaledSize(sourceWidth, sourceHeight);
  const canvas = document.createElement('canvas');
  canvas.width = target.width;
  canvas.height = target.height;

  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas 2D context unavailable');
  context.drawImage(source, 0, 0, target.width, target.height);

  const blob = await new Promise<Blob | null>((resolve) => {
    canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY);
  });
  if (!blob) throw new Error('Could not encode image');

  return {
    blob,
    previewUrl: URL.createObjectURL(blob),
    width: target.width,
    height: target.height,
  };
}

/** Capture the current video frame, downscaled. */
export async function captureFrame(video: HTMLVideoElement): Promise<ResizedImage> {
  // A live stream can be marked as playing before its intrinsic dimensions are
  // available. Drawing that frame creates a zero-sized JPEG and the server
  // quite correctly rejects it as an invalid image.
  if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
    await new Promise<void>((resolve) => {
      window.requestAnimationFrame(() => resolve());
    });
  }
  if (!video.videoWidth || !video.videoHeight) {
    throw new Error('Camera frame is not ready');
  }
  return drawToBlob(video, video.videoWidth, video.videoHeight);
}

/** Decode, downscale and re-encode a user-selected file. */
export async function resizeFile(file: File): Promise<ResizedImage> {
  const bitmap = await createImageBitmap(file);
  try {
    return await drawToBlob(bitmap, bitmap.width, bitmap.height);
  } finally {
    bitmap.close();
  }
}

export type FileRejection = 'type' | 'size' | null;

/** Client-side pre-check. A UX affordance, not a control (CLAUDE.md §3.3). */
export function validateFile(file: File): FileRejection {
  if (!(ACCEPTED_TYPES as readonly string[]).includes(file.type)) return 'type';
  if (file.size > MAX_UPLOAD_BYTES) return 'size';
  return null;
}
