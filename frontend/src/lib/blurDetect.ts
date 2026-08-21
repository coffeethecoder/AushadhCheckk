/**
 * Client-side image quality metrics for the capture gate (P5).
 *
 * These decide whether the capture button is enabled — they never influence a
 * verdict. The authoritative quality check happens in the ML service; this only
 * stops the user uploading a photo that is obviously unusable.
 *
 * Everything runs on a downscaled frame (see SAMPLE_WIDTH) so it is cheap enough
 * to call several times a second on a mid-range phone.
 */

/** Frames are sampled at this width before analysis. Cheap, and plenty. */
export const SAMPLE_WIDTH = 320;

export interface QualityMetrics {
  /** Variance of the Laplacian. Higher is sharper. */
  sharpness: number;
  /** Mean luma, 0–255. */
  brightness: number;
  /** Fraction of near-saturated pixels, 0–1. */
  glare: number;
}

/**
 * Thresholds. Tuned by eye on a laptop webcam — they need a pass against real
 * strip photos on real phones before the demo (L7). Keep them here, in one
 * place, so that retune is a single diff.
 */
export const THRESHOLDS = {
  minSharpness: 55,
  minBrightness: 45,
  maxBrightness: 215,
  maxGlare: 0.08,
} as const;

/** Rec. 601 luma. */
function luma(r: number, g: number, b: number): number {
  return 0.299 * r + 0.587 * g + 0.114 * b;
}

/** Compute metrics from raw RGBA pixels. */
export function measure(data: Uint8ClampedArray, width: number, height: number): QualityMetrics {
  const gray = new Float32Array(width * height);
  let sum = 0;
  let saturated = 0;

  for (let i = 0; i < width * height; i += 1) {
    const offset = i * 4;
    const r = data[offset] ?? 0;
    const g = data[offset + 1] ?? 0;
    const b = data[offset + 2] ?? 0;
    const value = luma(r, g, b);
    gray[i] = value;
    sum += value;
    if (value >= 250) saturated += 1;
  }

  const count = width * height;
  const brightness = count === 0 ? 0 : sum / count;
  const glare = count === 0 ? 0 : saturated / count;

  // Variance of the 4-neighbour Laplacian, skipping the border.
  let lapSum = 0;
  let lapSqSum = 0;
  let lapCount = 0;

  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const i = y * width + x;
      const centre = gray[i] ?? 0;
      const value =
        (gray[i - 1] ?? 0) +
        (gray[i + 1] ?? 0) +
        (gray[i - width] ?? 0) +
        (gray[i + width] ?? 0) -
        4 * centre;
      lapSum += value;
      lapSqSum += value * value;
      lapCount += 1;
    }
  }

  if (lapCount === 0) return { sharpness: 0, brightness, glare };
  const mean = lapSum / lapCount;
  const sharpness = lapSqSum / lapCount - mean * mean;

  return { sharpness, brightness, glare };
}

/** Ordered worst-first: the pill shows the most important problem, not all of them. */
export type QualityIssue = 'too_dark' | 'too_bright' | 'glare' | 'blurry' | null;

export function assess(metrics: QualityMetrics): QualityIssue {
  if (metrics.brightness < THRESHOLDS.minBrightness) return 'too_dark';
  if (metrics.brightness > THRESHOLDS.maxBrightness) return 'too_bright';
  if (metrics.glare > THRESHOLDS.maxGlare) return 'glare';
  if (metrics.sharpness < THRESHOLDS.minSharpness) return 'blurry';
  return null;
}

/** Draw a video frame to a scratch canvas and measure it. */
export function measureVideoFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
): QualityMetrics | null {
  const { videoWidth, videoHeight } = video;
  if (!videoWidth || !videoHeight) return null;

  const width = SAMPLE_WIDTH;
  const height = Math.max(1, Math.round((videoHeight / videoWidth) * width));
  canvas.width = width;
  canvas.height = height;

  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return null;

  context.drawImage(video, 0, 0, width, height);
  const { data } = context.getImageData(0, 0, width, height);
  return measure(data, width, height);
}
