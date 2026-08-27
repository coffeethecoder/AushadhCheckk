// P4 — Reset password  ·  /reset-password/:token
//
// The token is single-use with a 15-minute expiry, and is invalidated on use and
// on any password change (§3.1). We cannot know it is valid until we try, so the
// invalid/expired path is a first-class state rather than an error toast.
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import * as authApi from '../../api/auth';
import { ApiError } from '../../api/types';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { cn } from '../../lib/cn';
import { MIN_PASSWORD_LENGTH, assessPassword } from '../../lib/password';
import { PasswordInput } from '../../components/ui/PasswordInput';

export default function ResetPassword() {
  const { t } = useTranslation();
  const { token } = useParams<{ token: string }>();
  const [password, setPassword] = useState('');
  const [touched, setTouched] = useState(false);

  const assessment = assessPassword(password);

  const reset = useMutation({
    mutationFn: () => authApi.resetPassword({ token: token ?? '', password }),
  });

  const tokenRejected =
    reset.error instanceof ApiError && (reset.error.status === 400 || reset.error.status === 404);

  const field =
    'mt-1 w-full rounded-lg border border-slate-400 px-3 py-2.5 text-base text-slate-900 transition-colors hover:border-slate-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  if (reset.isSuccess) {
    return (
      <div className="mx-auto max-w-md px-4 py-12 sm:px-6">
        <Card>
          <CardTitle>{t('reset.doneTitle')}</CardTitle>
          <p className="mt-2 text-sm text-slate-700">{t('reset.doneBody')}</p>
          <Link to="/login" className="mt-4 inline-block">
            <Button>{t('reset.signIn')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  if (tokenRejected) {
    return (
      <div className="mx-auto max-w-md px-4 py-12 sm:px-6">
        <Card className="border-verdict-no-alert-border bg-verdict-no-alert-bg">
          <CardTitle>{t('reset.invalidTitle')}</CardTitle>
          <p className="mt-2 text-sm text-slate-700">{t('reset.invalidBody')}</p>
          <Link to="/forgot-password" className="mt-4 inline-block">
            <Button>{t('reset.requestNew')}</Button>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md px-4 py-8 sm:px-6 sm:py-12">
      <h1 className="text-xl font-semibold text-brand-900">{t('reset.title')}</h1>

      <Card className="mt-6">
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            setTouched(true);
            if (!assessment.acceptable) return;
            reset.mutate();
          }}
        >
          <label className="block">
            <span className="text-sm font-medium text-slate-800">{t('reset.password')}</span>
            <PasswordInput
              value={password}
              onChange={setPassword}
              autoComplete="new-password"
              className={cn(field, touched && !assessment.acceptable && 'border-danger')}
            />
          </label>

          <p className="mt-2 text-xs text-slate-600">
            {assessment.problem === 'too_common'
              ? t('auth.register.strength.tooCommon')
              : t('auth.register.passwordHint', { min: MIN_PASSWORD_LENGTH })}
          </p>

          <Button type="submit" size="lg" className="mt-6 w-full" disabled={reset.isPending}>
            {reset.isPending ? t('reset.submitting') : t('reset.submit')}
          </Button>
        </form>
      </Card>
    </div>
  );
}
