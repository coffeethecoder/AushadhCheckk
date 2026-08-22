import { describe, expect, it } from 'vitest';
import { assess, measure, THRESHOLDS } from './blurDetect';

/**
 * The camera path cannot be exercised in CI, so the gate's maths is tested
 * directly. These are the thresholds that decide whether the capture button
 * unlocks — if they drift, users get told "Ready" for photos the OCR cannot read.
 */

const W = 32;
const H = 32;

/** Build an RGBA buffer from a per-pixel grey function. */
function frame(grey: (x: number, y: number) => number): Uint8ClampedArray {
  const data = new Uint8ClampedArray(W * H * 4);
  for (let y = 0; y < H; y += 1) {
    for (let x = 0; x < W; x += 1) {
      const offset = (y * W + x) * 4;
      const value = grey(x, y);
      data[offset] = value;
      data[offset + 1] = value;
      data[offset + 2] = value;
      data[offset + 3] = 255;
    }
  }
  return data;
}

describe('measure', () => {
  it('reports a flat frame as having no detail', () => {
    const metrics = measure(
      frame(() => 128),
      W,
      H,
    );
    expect(metrics.sharpness).toBeCloseTo(0, 5);
    expect(metrics.brightness).toBeCloseTo(128, 5);
    expect(metrics.glare).toBe(0);
  });

  it('scores a high-contrast checkerboard as sharp', () => {
    const metrics = measure(
      frame((x, y) => ((x + y) % 2 === 0 ? 0 : 255)),
      W,
      H,
    );
    expect(metrics.sharpness).toBeGreaterThan(THRESHOLDS.minSharpness);
  });

  it('measures brightness of a dark frame', () => {
    expect(
      measure(
        frame(() => 10),
        W,
        H,
      ).brightness,
    ).toBeCloseTo(10, 5);
  });

  it('counts near-saturated pixels as glare', () => {
    // Top quarter blown out, rest mid-grey.
    const metrics = measure(
      frame((_x, y) => (y < H / 4 ? 255 : 120)),
      W,
      H,
    );
    expect(metrics.glare).toBeCloseTo(0.25, 2);
  });
});

describe('assess', () => {
  const sharp = THRESHOLDS.minSharpness + 50;

  it('passes a well-exposed, sharp, glare-free frame', () => {
    expect(assess({ sharpness: sharp, brightness: 130, glare: 0 })).toBeNull();
  });

  it('reports darkness before anything else', () => {
    // A dark frame is also blurry by this measure; the user needs the actionable
    // problem, not the downstream symptom.
    expect(assess({ sharpness: 0, brightness: 5, glare: 0 })).toBe('too_dark');
  });

  it('reports over-exposure', () => {
    expect(assess({ sharpness: sharp, brightness: 250, glare: 0 })).toBe('too_bright');
  });

  it('reports glare ahead of blur', () => {
    expect(assess({ sharpness: 0, brightness: 130, glare: 0.5 })).toBe('glare');
  });

  it('reports blur when exposure and glare are fine', () => {
    expect(assess({ sharpness: THRESHOLDS.minSharpness - 1, brightness: 130, glare: 0 })).toBe(
      'blurry',
    );
  });

  it('treats the thresholds as inclusive boundaries', () => {
    expect(assess({ sharpness: sharp, brightness: THRESHOLDS.minBrightness, glare: 0 })).toBeNull();
    expect(assess({ sharpness: sharp, brightness: THRESHOLDS.maxBrightness, glare: 0 })).toBeNull();
  });
});
