/**
 * Samples the live preview and reports whether it is worth capturing (P5).
 *
 * The capture button stays disabled until this reports `ready`, so the user is
 * steered away from photos the OCR cannot read — rather than being told after a
 * multi-second round trip.
 *
 * This gates CAPTURE only. It has no bearing on the verdict (Invariant I1).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { assess, measureVideoFrame } from '../lib/blurDetect';
import type { QualityIssue, QualityMetrics } from '../lib/blurDetect';

/** ~3 samples a second: responsive without pinning the main thread. */
const SAMPLE_INTERVAL_MS = 320;

/** Consecutive good frames required before enabling capture. */
const STABLE_FRAMES = 2;

interface UseQualityGateResult {
  issue: QualityIssue;
  ready: boolean;
  metrics: QualityMetrics | null;
}

export function useQualityGate(
  videoRef: React.RefObject<HTMLVideoElement | null>,
  active: boolean,
): UseQualityGateResult {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const goodStreak = useRef(0);
  const [issue, setIssue] = useState<QualityIssue>('blurry');
  const [ready, setReady] = useState(false);
  const [metrics, setMetrics] = useState<QualityMetrics | null>(null);

  const sample = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    canvasRef.current ??= document.createElement('canvas');

    const next = measureVideoFrame(video, canvasRef.current);
    if (!next) return;

    setMetrics(next);
    const nextIssue = assess(next);
    setIssue(nextIssue);

    // Require a short streak so the pill does not flicker between "Ready" and
    // "Hold steady" while the user is still framing the strip.
    if (nextIssue === null) {
      goodStreak.current += 1;
      if (goodStreak.current >= STABLE_FRAMES) setReady(true);
    } else {
      goodStreak.current = 0;
      setReady(false);
    }
  }, [videoRef]);

  useEffect(() => {
    if (!active) return;
    // Ref mutation, not state — safe inside an effect body.
    goodStreak.current = 0;
    const timer = window.setInterval(sample, SAMPLE_INTERVAL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [active, sample]);

  // Derived rather than reset: while the camera is not live there is nothing to
  // report, and deriving avoids a cascading render on every activation.
  return {
    issue: active ? issue : 'blurry',
    ready: active && ready,
    metrics: active ? metrics : null,
  };
}
