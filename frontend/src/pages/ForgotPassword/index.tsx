// P4 — Forgot password  ·  /forgot-password
//
// The confirmation is IDENTICAL whether or not the address has an account.
// Saying "no account found" turns this form into an account-enumeration oracle,
// which matters more here than usual: an account list for this product is a
// list of people who check medicines (CLAUDE.md §3.1).
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { MailCheck } from 'lucide-react';
import * as authApi from '../../api/auth';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';

export default function ForgotPassword() {
  const { t } = useTranslation();
  const [email, setEmail] = useState('');

  const send = useMutation({
    mutationFn: () => authApi.forgotPassword(email.trim()),
  });

  const field =
    'mt-1 w-full rounded-lg border border-slate-400 px-3 py-2.5 text-base text-slate-900 transition-colors hover:border-slate-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  if (send.isSuccess) {
    return (
      <div className="mx-auto max-w-md px-4 py-12 sm:px-6">
        <Card>
          <MailCheck aria-hidden className="size-7 text-brand-900" />
          <CardTitle className="mt-3">{t('forgot.sentTitle')}</CardTitle>
          <p className="mt-2 text-sm text-slate-700">{t('forgot.sentBody')}</p>
          <Link to="/login" className="mt-4 inline-block">
            <Button variant="secondary">{t('forgot.backToLogin')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md px-4 py-8 sm:px-6 sm:py-12">
      <h1 className="text-xl font-semibold text-brand-900">{t('forgot.title')}</h1>
      <p className="mt-2 text-sm text-slate-600">{t('forgot.lead')}</p>

      <Card className="mt-6">
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            if (email.trim() === '') return;
            send.mutate();
          }}
        >
          <label className="block">
            <span className="text-sm font-medium text-slate-800">{t('forgot.email')}</span>
            <input
              type="email"
              value={email}
              onChange={(event) => {
                setEmail(event.target.value);
              }}
              autoComplete="email"
              autoCapitalize="none"
              autoCorrect="off"
              className={field}
            />
          </label>

          {send.isError && (
            <p
              role="alert"
              className="mt-4 rounded-lg bg-verdict-recalled-bg p-3 text-sm text-danger"
            >
              {t('forgot.error')}
            </p>
          )}

          <Button type="submit" size="lg" className="mt-6 w-full" disabled={send.isPending}>
            {send.isPending ? t('forgot.submitting') : t('forgot.submit')}
          </Button>
        </form>
      </Card>

      <p className="mt-6 text-center text-sm">
        <Link to="/login" className="text-info underline underline-offset-2 hover:no-underline">
          {t('forgot.backToLogin')}
        </Link>
      </p>
    </div>
  );
}
