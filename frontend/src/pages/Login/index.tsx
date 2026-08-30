// P3 — Login  ·  /login
//
// Signing in is optional in this product: guests can scan. So the page opens by
// saying so rather than implying a wall, and the reason to sign in is the
// backward channel — history and alerts.
import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { Pill } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { ApiError } from '../../api/types';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { cn } from '../../lib/cn';
import { PasswordInput } from '../../components/ui/PasswordInput';

interface LocationState {
  /** Set by RoleGuard when it bounces someone off a protected route. */
  from?: string;
}

export default function Login() {
  const { t } = useTranslation();
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(true);
  const [touched, setTouched] = useState(false);

  const from = (location.state as LocationState | null)?.from;

  const signIn = useMutation({
    mutationFn: () => login(email.trim(), password),
    onSuccess: () => {
      // Return them to whatever they were trying to reach (P3).
      void navigate(from ?? '/', { replace: true });
    },
  });

  /**
   * Error copy stays generic on a bad credential — never reveal whether the
   * account exists (CLAUDE.md §3.1). We distinguish only rate limiting and
   * network failure, because those tell the user something actionable without
   * leaking anything.
   */
  const errorKey = (() => {
    const error = signIn.error;
    if (!(error instanceof ApiError)) return signIn.isError ? 'generic' : null;
    if (error.isOffline) return 'offline';
    if (error.status === 429) return 'rateLimited';
    if (error.status === 401) return 'invalid';
    return 'generic';
  })();

  const missing = touched && (email.trim() === '' || password === '');

  // `border-slate-300` has to survive whatever is appended after it. The two
  // fields below used to override it with `border-white/55` to match the
  // frosted card, which rendered a white border on white — the inputs were
  // invisible until focused.
  const field =
    'mt-1 w-full rounded-lg border border-slate-400 px-3 py-2.5 text-base text-slate-900 transition-colors hover:border-slate-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  return (
    <div className="relative min-h-screen overflow-hidden bg-slate-50 px-4 py-8 sm:px-6 sm:py-12">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 overflow-hidden text-brand-800/10"
      >
        <Pill
          className="absolute -left-5 top-20 size-32 rotate-[-28deg] sm:left-[10%] sm:top-28 sm:size-40"
          strokeWidth={1}
        />
        <Pill
          className="absolute right-[-1.5rem] top-[18%] size-40 rotate-12 sm:right-[10%] sm:size-48"
          strokeWidth={1}
        />
        <Pill
          className="absolute bottom-10 left-[6%] size-24 rotate-[-12deg] sm:size-32"
          strokeWidth={1}
        />
        <Pill
          className="absolute bottom-[-1rem] right-[12%] size-28 rotate-[35deg] sm:size-36"
          strokeWidth={1}
        />
      </div>
      <div className="relative mx-auto max-w-md">
        <div className="text-center">
          <h1 className="text-3xl font-bold tracking-tight text-brand-900">
            {t('auth.login.title')}
          </h1>
          <p className="mt-2 text-sm leading-6 text-slate-700">{t('auth.login.lead')}</p>
        </div>

        <Card className="mt-7 border-brand-200/80 bg-white/75 shadow-[0_24px_70px_rgba(15,23,42,0.14)] backdrop-blur-xl transition-all duration-300 hover:-translate-y-0.5 hover:border-brand-300 hover:bg-white/85 hover:shadow-[0_28px_80px_rgba(15,23,42,0.18)]">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setTouched(true);
              if (email.trim() === '' || password === '') return;
              signIn.mutate();
            }}
            noValidate
          >
            <label className="block">
              <span className="text-sm font-medium text-slate-800">{t('auth.login.email')}</span>
              <input
                type="email"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                }}
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                className={cn(
                  field,
                  'bg-white/85 placeholder:text-slate-500',
                  missing && email.trim() === '' && 'border-danger',
                )}
              />
            </label>

            <label className="mt-4 block">
              <span className="text-sm font-medium text-slate-800">{t('auth.login.password')}</span>
              <PasswordInput
                value={password}
                onChange={setPassword}
                autoComplete="current-password"
                className={cn(field, 'bg-white/85', missing && password === '' && 'border-danger')}
              />
            </label>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(event) => {
                    setRemember(event.target.checked);
                  }}
                  className="size-4"
                />
                {t('auth.login.remember')}
              </label>

              <Link
                to="/forgot-password"
                className="text-sm text-info underline underline-offset-2 hover:no-underline"
              >
                {t('auth.login.forgot')}
              </Link>
            </div>

            {errorKey && (
              <p
                role="alert"
                className="mt-4 rounded-lg bg-verdict-recalled-bg p-3 text-sm text-danger"
              >
                {t(`auth.login.errors.${errorKey}`)}
              </p>
            )}

            <Button type="submit" size="lg" className="mt-6 w-full" disabled={signIn.isPending}>
              {signIn.isPending ? t('auth.login.submitting') : t('auth.login.submit')}
            </Button>
          </form>
        </Card>

        <p className="mt-6 text-center text-sm text-slate-700">
          {t('auth.login.noAccount')}{' '}
          <Link
            to="/register"
            state={from ? { from } : undefined}
            className="text-info underline underline-offset-2 hover:no-underline"
          >
            {t('auth.login.createOne')}
          </Link>
        </p>
      </div>
    </div>
  );
}
