/**
 * Framing guide drawn over the live preview (P5).
 *
 * Corner markers rather than a full rectangle: they direct the eye without
 * hiding the strip behind a border, and they survive a busy background.
 * The aspect ratio is deliberately wide — a blister strip's batch/expiry panel
 * is a long, thin band.
 */
export function OverlayGuide({ children }: { children?: React.ReactNode }) {
  const corner = 'absolute size-7 border-white/90';

  return (
    <div aria-hidden className="pointer-events-none absolute inset-0">
      {/* Dim everything outside the guide so the target area stands out. */}
      <div className="absolute inset-0 bg-black/45" />

      <div className="absolute left-1/2 top-1/2 aspect-[5/2] w-[86%] max-w-md -translate-x-1/2 -translate-y-1/2">
        {/* Punch the guide area back out of the dimming layer. */}
        <div className="absolute inset-0 rounded-lg bg-transparent shadow-[0_0_0_9999px_rgba(0,0,0,0.45)]" />
        <div className={`${corner} -left-px -top-px rounded-tl-lg border-l-3 border-t-3`} />
        <div className={`${corner} -right-px -top-px rounded-tr-lg border-r-3 border-t-3`} />
        <div className={`${corner} -bottom-px -left-px rounded-bl-lg border-b-3 border-l-3`} />
        <div className={`${corner} -bottom-px -right-px rounded-br-lg border-b-3 border-r-3`} />
      </div>

      {children}
    </div>
  );
}
