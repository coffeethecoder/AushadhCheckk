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
      <div className="absolute left-1/2 top-1/2 aspect-[5/2] w-[86%] max-w-md -translate-x-1/2 -translate-y-1/2">
        {/* Dim everything outside the guide, and only outside it.
            The huge spread shadow on a transparent box is what does this: the
            box itself stays clear and the shadow floods the rest of the frame.
            A second full-bleed `bg-black/45` layer used to sit underneath, which
            tinted the cutout too — the target area was the one part of the
            preview that had to stay true, and it was 45% dark. */}
        <div className="absolute inset-0 rounded-lg bg-transparent shadow-[0_0_0_9999px_rgba(0,0,0,0.55)]" />
        <div className={`${corner} -left-px -top-px rounded-tl-lg border-l-3 border-t-3`} />
        <div className={`${corner} -right-px -top-px rounded-tr-lg border-r-3 border-t-3`} />
        <div className={`${corner} -bottom-px -left-px rounded-bl-lg border-b-3 border-l-3`} />
        <div className={`${corner} -bottom-px -right-px rounded-br-lg border-b-3 border-r-3`} />
      </div>

      {children}
    </div>
  );
}
