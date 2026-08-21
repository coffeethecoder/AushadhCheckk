import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/cn';

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  /** Renders without the default padding, for tables and lists. */
  flush?: boolean;
}

export function Card({ children, className, flush = false, ...rest }: CardProps) {
  return (
    <div
      className={cn('rounded-xl border border-slate-200 bg-white', flush ? '' : 'p-5', className)}
      {...rest}
    >
      {children}
    </div>
  );
}

export function CardHeader({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        'flex items-center justify-between gap-3 border-b border-slate-200 p-5',
        className,
      )}
    >
      {children}
    </div>
  );
}

export function CardTitle({ children, className }: { children: ReactNode; className?: string }) {
  return <h2 className={cn('text-base font-semibold text-brand-900', className)}>{children}</h2>;
}
