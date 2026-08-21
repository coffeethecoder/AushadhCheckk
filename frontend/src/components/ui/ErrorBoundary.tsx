import { Component } from 'react';
import type { ErrorInfo, ReactNode } from 'react';

/**
 * Global error boundary (§7 Foundation). Shows a generic message — never a
 * stack trace or error detail, which can leak internals (CLAUDE.md §3.11).
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { hasError: boolean }> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    // TODO: forward to the error tracker with PII redacted (CLAUDE.md §3.9).
    void error;
    void info;
  }

  override render(): ReactNode {
    if (!this.state.hasError) return this.props.children;
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <h1 className="text-lg font-semibold text-brand-900">Something went wrong</h1>
        <p className="mt-2 text-sm text-slate-600">
          The page could not be loaded. This is our problem, not yours.
        </p>
        <a href="/" className="mt-4 inline-block text-sm text-info underline underline-offset-2">
          Back to home
        </a>
      </div>
    );
  }
}
