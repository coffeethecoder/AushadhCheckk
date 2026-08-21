import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/cn';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
type Size = 'sm' | 'md' | 'lg';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  children: ReactNode;
}

// No `success` variant, and nothing green. A green button in this product would
// read as a safety signal (Invariant I2).
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-brand-900 text-white hover:bg-brand-800 focus-visible:outline-brand-900',
  secondary:
    'bg-white text-brand-900 ring-1 ring-inset ring-slate-300 hover:bg-slate-50 focus-visible:outline-brand-900',
  ghost: 'bg-transparent text-brand-900 hover:bg-slate-100 focus-visible:outline-brand-900',
  danger: 'bg-danger text-white hover:brightness-110 focus-visible:outline-danger',
};

// Large tap targets: this is used one-handed at a pharmacy counter (§7).
const SIZES: Record<Size, string> = {
  sm: 'min-h-9 px-3 text-sm gap-1.5',
  md: 'min-h-11 px-4 text-sm gap-2',
  lg: 'min-h-13 px-6 text-base gap-2.5',
};

export function Button({
  variant = 'primary',
  size = 'md',
  className,
  type = 'button',
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex items-center justify-center rounded-lg font-medium transition',
        'focus-visible:outline-2 focus-visible:outline-offset-2',
        'disabled:cursor-not-allowed disabled:opacity-50',
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
