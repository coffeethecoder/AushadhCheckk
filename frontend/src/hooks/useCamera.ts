/**
 * Live camera access for P5.
 *
 * getUserMedia needs a secure context. localhost counts; a phone on the LAN over
 * plain HTTP does not, and it fails in a way that looks like a broken app rather
 * than a missing certificate (CLAUDE.md §3.7). `unsupported` covers that case so
 * the UI can say something true instead of hanging.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

export type CameraState =
  'idle' | 'starting' | 'live' | 'denied' | 'unavailable' | 'unsupported' | 'error';

/** Non-standard but widely implemented on Android Chrome. */
interface TorchConstraint extends MediaTrackConstraintSet {
  torch?: boolean;
}

interface UseCameraResult {
  videoRef: React.RefObject<HTMLVideoElement | null>;
  state: CameraState;
  start: () => Promise<void>;
  stop: () => void;
  torchSupported: boolean;
  torchOn: boolean;
  toggleTorch: () => Promise<void>;
}

export function useCamera(): UseCameraResult {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [state, setState] = useState<CameraState>('idle');
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);

  // Bumped by every start and every stop. A start that finishes after its
  // token has moved on knows it was superseded or cancelled, and hangs up its
  // own stream instead of leaking it.
  const sessionRef = useRef(0);

  const stop = useCallback(() => {
    sessionRef.current += 1;
    streamRef.current?.getTracks().forEach((track) => {
      track.stop();
    });
    streamRef.current = null;
    setTorchOn(false);
    setState('idle');
  }, []);

  const start = useCallback(async () => {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setState('unsupported');
      return;
    }

    const session = (sessionRef.current += 1);

    setState('starting');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        // Rear camera for reading a strip. `ideal` rather than `exact`, so a
        // laptop with only a front camera still works instead of throwing.
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      });

      // The permission prompt and device warm-up happen inside that await, and
      // the user can leave in the meantime — switch tabs, navigate away, close
      // the sheet. Unmount cleanup already ran by then and found streamRef
      // still null, so it stopped nothing; without this check the stream
      // arriving now would be owned by a component that no longer exists and
      // the camera light would stay on until the tab was closed.
      if (session !== sessionRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = stream;
      const video = videoRef.current;
      if (video) {
        video.srcObject = stream;
        await video.play().catch(() => undefined);
      }

      const track = stream.getVideoTracks()[0];
      const capabilities = track?.getCapabilities?.() as
        (MediaTrackCapabilities & { torch?: boolean }) | undefined;
      setTorchSupported(Boolean(capabilities?.torch));

      setState('live');
    } catch (error) {
      if (error instanceof DOMException) {
        if (error.name === 'NotAllowedError' || error.name === 'SecurityError') {
          setState('denied');
          return;
        }
        if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') {
          setState('unavailable');
          return;
        }
      }
      setState('error');
    }
  }, []);

  const toggleTorch = useCallback(async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track || !torchSupported) return;
    const next = !torchOn;
    try {
      await track.applyConstraints({ advanced: [{ torch: next } as TorchConstraint] });
      setTorchOn(next);
    } catch {
      // Some devices advertise torch and then refuse it. Hide the control
      // rather than leaving a button that does nothing.
      setTorchSupported(false);
    }
  }, [torchOn, torchSupported]);

  // Release the camera on unmount. A recording indicator left on after the user
  // navigates away is alarming, and rightly so.
  useEffect(() => stop, [stop]);

  return { videoRef, state, start, stop, torchSupported, torchOn, toggleTorch };
}
