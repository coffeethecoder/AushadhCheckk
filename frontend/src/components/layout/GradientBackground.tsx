import type { ReactNode } from 'react';

export default function GradientBackground({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen w-full bg-gradient-to-r from-[#78B8BA] via-[#8FC9BE] to-[#C5E5B4]">
      {children}
    </div>
  );
}
