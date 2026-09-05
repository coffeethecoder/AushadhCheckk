// P2 — Register  ·  /register
//
// The role selector is the first field because it changes the rest of the form
// (§8). It offers patient and pharmacist ONLY — the server must reject an
// `admin` role from client input, and offering it here would invite exactly the
// request CLAUDE.md §3.2 forbids. Admin accounts are made by an admin, with an
// audit record.
//
// Collect the minimum (§3.9): no date of birth, no address except a pharmacy's
// business address, no location.
import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { Pill } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { ApiError } from '../../api/types';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { LANGUAGE_LABELS, SUPPORTED_LANGUAGES } from '../../i18n/config';
import { useLanguage } from '../../contexts/LanguageContext';
import { cn } from '../../lib/cn';
import { MIN_PASSWORD_LENGTH, assessPassword } from '../../lib/password';
import { PasswordInput } from '../../components/ui/PasswordInput';

type SignupRole = 'patient' | 'pharmacist';

interface LocationState {
  from?: string;
  role?: SignupRole;
  /** Set by P7 Zone 5 when a guest taps "Notify me about this batch". */
  monitorScanId?: string;
}

const STRENGTH_WIDTH = ['w-0', 'w-1/4', 'w-2/4', 'w-3/4', 'w-full'];

/** Amber through to brand navy. Nothing green — see Invariant I2. */
const STRENGTH_COLOUR = [
  'bg-slate-200',
  'bg-verdict-recalled',
  'bg-verdict-no-alert',
  'bg-brand-500',
  'bg-brand-900',
];

export default function Register() {
  const { t } = useTranslation();
  const { register } = useAuth();
  const { language } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state ?? {}) as LocationState;

  const [role, setRole] = useState<SignupRole>(state.role ?? 'patient');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [preferred, setPreferred] = useState<string>(language);
  const [pharmacyName, setPharmacyName] = useState('');
  const [licenseNumber, setLicenseNumber] = useState('');
  const [pharmacyAddress, setPharmacyAddress] = useState('');
  const [consent, setConsent] = useState(false);
  const [touched, setTouched] = useState(false);

  const assessment = assessPassword(password);
  const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());

  const pharmacistComplete =
    role !== 'pharmacist' ||
    (pharmacyName.trim() !== '' && licenseNumber.trim() !== '' && pharmacyAddress.trim() !== '');

  const valid =
    name.trim() !== '' && emailValid && assessment.acceptable && consent && pharmacistComplete;

  const create = useMutation({
    mutationFn: () =>
      register({
        name: name.trim(),
        email: email.trim(),
        password,
        language: preferred,
        role,
        ...(role === 'pharmacist'
          ? {
              pharmacyName: pharmacyName.trim(),
              drugLicenseNumber: licenseNumber.trim(),
              pharmacyAddress: pharmacyAddress.trim(),
            }
          : {}),
      }),
    onSuccess: () => {
      // A guest who came here from Zone 5 wanted one thing: to be told if that
      // batch is ever flagged. Put them back on it.
      if (state.monitorScanId) {
        void navigate(`/scan/result/${state.monitorScanId}`, { replace: true });
        return;
      }
      void navigate(state.from ?? '/', { replace: true });
    },
  });

  const errorKey = (() => {
    const error = create.error;
    if (!(error instanceof ApiError)) return create.isError ? 'generic' : null;
    if (error.isOffline) return 'offline';
    // Deliberately vague: a distinct "email already registered" is an account
    // enumeration oracle (§3.1).
    if (error.status === 409 || error.status === 422) return 'taken';
    return 'generic';
  })();

  const field =
    'mt-1 w-full rounded-lg border border-slate-400 px-3 py-2.5 text-base text-slate-900 transition-colors hover:border-slate-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

  const roleOption = (value: SignupRole, titleKey: string, hintKey: string) => (
    <label
      key={value}
      className={cn(
        'flex cursor-pointer gap-3 rounded-lg border p-4 transition',
        role === value
          ? 'border-brand-500 bg-brand-50'
          : 'border-slate-300 bg-white hover:bg-slate-50',
      )}
    >
      <input
        type="radio"
        name="role"
        checked={role === value}
        onChange={() => {
          setRole(value);
        }}
        className="mt-0.5 size-4 shrink-0"
      />
      <span>
        <span className="block text-sm font-medium text-brand-900">{t(titleKey)}</span>
        <span className="mt-0.5 block text-sm text-slate-600">{t(hintKey)}</span>
      </span>
    </label>
  );

  return (
    <div className="relative min-h-screen overflow-hidden bg-slate-50 px-4 py-8 sm:px-6 sm:py-12">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 overflow-hidden text-brand-800/10"
      >
        <Pill
          className="absolute -left-6 top-20 size-32 rotate-[-28deg] sm:left-[8%] sm:top-28 sm:size-40"
          strokeWidth={1}
        />
        <Pill
          className="absolute right-[-1.5rem] top-[14%] size-40 rotate-12 sm:right-[8%] sm:size-48"
          strokeWidth={1}
        />
        <Pill
          className="absolute bottom-10 left-[5%] size-24 rotate-[-12deg] sm:size-32"
          strokeWidth={1}
        />
        <Pill
          className="absolute bottom-[-1rem] right-[10%] size-28 rotate-[35deg] sm:size-36"
          strokeWidth={1}
        />
      </div>
      <div className="relative mx-auto max-w-lg">
        <div className="text-center">
          <h1 className="text-3xl font-bold tracking-tight text-brand-900">
            {t('auth.register.title')}
          </h1>
          <p className="mt-2 text-sm leading-6 text-slate-700">{t('auth.register.lead')}</p>
        </div>

        <Card className="mt-7 border-brand-200/80 bg-white/75 shadow-[0_24px_70px_rgba(15,23,42,0.14)] backdrop-blur-xl transition-all duration-300 hover:-translate-y-0.5 hover:border-brand-300 hover:bg-white/85 hover:shadow-[0_28px_80px_rgba(15,23,42,0.18)]">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setTouched(true);
              if (!valid) return;
              create.mutate();
            }}
            noValidate
          >
            <fieldset>
              <legend className="text-sm font-medium text-slate-800">
                {t('auth.register.roleLabel')}
              </legend>
              <div className="mt-2 space-y-2">
                {roleOption(
                  'patient',
                  'auth.register.rolePatient',
                  'auth.register.rolePatientHint',
                )}
                {roleOption(
                  'pharmacist',
                  'auth.register.rolePharmacist',
                  'auth.register.rolePharmacistHint',
                )}
              </div>
            </fieldset>

            <label className="mt-5 block">
              <span className="text-sm font-medium text-slate-800">{t('auth.register.name')}</span>
              <input
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                }}
                autoComplete="name"
                className={cn(field, touched && name.trim() === '' && 'border-danger')}
              />
            </label>

            <label className="mt-4 block">
              <span className="text-sm font-medium text-slate-800">{t('auth.register.email')}</span>
              <input
                type="email"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                }}
                autoComplete="email"
                autoCapitalize="none"
                autoCorrect="off"
                className={cn(field, touched && !emailValid && 'border-danger')}
              />
              {touched && !emailValid && (
                <span className="mt-1 block text-sm text-danger">
                  {t('auth.register.invalidEmail')}
                </span>
              )}
            </label>

            <label className="mt-4 block">
              <span className="text-sm font-medium text-slate-800">
                {t('auth.register.password')}
              </span>
              <PasswordInput
                value={password}
                onChange={setPassword}
                autoComplete="new-password"
                className={cn(field, touched && !assessment.acceptable && 'border-danger')}
              />
            </label>

            {/* Strength is guidance. Only length and the common-password list
              actually block submission — no arbitrary complexity rules (§3.1). */}
            <div className="mt-2" aria-live="polite">
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                <div
                  className={cn(
                    'h-full rounded-full transition-all',
                    STRENGTH_WIDTH[assessment.score],
                    STRENGTH_COLOUR[assessment.score],
                  )}
                />
              </div>
              <p className="mt-1.5 text-xs text-slate-600">
                {password === ''
                  ? t('auth.register.passwordHint', { min: MIN_PASSWORD_LENGTH })
                  : assessment.problem === 'too_short'
                    ? t('auth.register.strength.tooShort', { min: MIN_PASSWORD_LENGTH })
                    : assessment.problem === 'too_common'
                      ? t('auth.register.strength.tooCommon')
                      : `${t('auth.register.strength.label')}: ${t(
                          `auth.register.strength.${assessment.strength}`,
                        )}`}
              </p>
            </div>

            <label className="mt-4 block">
              <span className="text-sm font-medium text-slate-800">
                {t('auth.register.language')}
              </span>
              <select
                value={preferred}
                onChange={(event) => {
                  setPreferred(event.target.value);
                }}
                className={field}
              >
                {SUPPORTED_LANGUAGES.map((code) => (
                  <option key={code} value={code}>
                    {LANGUAGE_LABELS[code]}
                  </option>
                ))}
              </select>
            </label>

            {/* Only a pharmacy's business address — never a person's (§3.9). */}
            {role === 'pharmacist' && (
              <div className="mt-4 space-y-4 rounded-lg border border-slate-200 bg-slate-50 p-4">
                <label className="block">
                  <span className="text-sm font-medium text-slate-800">
                    {t('auth.register.pharmacyName')}
                  </span>
                  <input
                    value={pharmacyName}
                    onChange={(event) => {
                      setPharmacyName(event.target.value);
                    }}
                    className={cn(field, touched && pharmacyName.trim() === '' && 'border-danger')}
                  />
                </label>
                <label className="block">
                  <span className="text-sm font-medium text-slate-800">
                    {t('auth.register.licenseNumber')}
                  </span>
                  <input
                    value={licenseNumber}
                    onChange={(event) => {
                      setLicenseNumber(event.target.value);
                    }}
                    autoCapitalize="characters"
                    autoCorrect="off"
                    className={cn(field, touched && licenseNumber.trim() === '' && 'border-danger')}
                  />
                </label>
                <label className="block">
                  <span className="text-sm font-medium text-slate-800">
                    {t('auth.register.pharmacyAddress')}
                  </span>
                  <textarea
                    value={pharmacyAddress}
                    onChange={(event) => {
                      setPharmacyAddress(event.target.value);
                    }}
                    rows={2}
                    className={cn(
                      field,
                      touched && pharmacyAddress.trim() === '' && 'border-danger',
                    )}
                  />
                </label>
              </div>
            )}

            <label className="mt-5 flex items-start gap-3 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={consent}
                onChange={(event) => {
                  setConsent(event.target.checked);
                }}
                className="mt-0.5 size-4 shrink-0"
              />
              <span>{t('auth.register.consent')}</span>
            </label>
            {touched && !consent && (
              <p role="alert" className="mt-1 text-sm text-danger">
                {t('auth.register.consentRequired')}
              </p>
            )}

            {errorKey && (
              <p
                role="alert"
                className="mt-4 rounded-lg bg-verdict-recalled-bg p-3 text-sm text-danger"
              >
                {t(`auth.register.errors.${errorKey}`)}
              </p>
            )}

            <Button type="submit" size="lg" className="mt-6 w-full" disabled={create.isPending}>
              {create.isPending ? t('auth.register.submitting') : t('auth.register.submit')}
            </Button>

            <p className="mt-3 text-xs text-slate-500">{t('auth.register.privacyNote')}</p>
          </form>
        </Card>

        <p className="mt-6 text-center text-sm text-slate-700">
          {t('auth.register.haveAccount')}{' '}
          <Link to="/login" className="text-info underline underline-offset-2 hover:no-underline">
            {t('auth.register.signIn')}
          </Link>
        </p>
      </div>
    </div>
  );
}
