// P20 — Settings  ·  /settings
//
// The "Your data" section is not a nice-to-have. Export and deletion are DPDP
// obligations (CLAUDE.md §3.9), and scan history is health-adjacent data — it
// says what medicines a person takes. So both are here, plainly, rather than
// buried behind a support email.
//
// Account deletion also silently ends monitoring on every batch the user has
// scanned. That consequence is stated before the button, not after.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Trash2, Wifi, WifiOff } from 'lucide-react';
import * as authApi from '../../api/auth';
import * as registryApi from '../../api/registry';
import { ApiError } from '../../api/types';
import type { NotificationPreferences } from '../../api/types';
import { Button } from '../../components/ui/Button';
import { Card, CardTitle } from '../../components/ui/Card';
import { useAuth } from '../../contexts/AuthContext';
import { useLanguage } from '../../contexts/LanguageContext';
import { useOffline } from '../../contexts/OfflineContext';
import { LANGUAGE_LABELS, SUPPORTED_LANGUAGES, isLanguage } from '../../i18n/config';
import { formatDate } from '../../lib/format';
import { MIN_PASSWORD_LENGTH, assessPassword } from '../../lib/password';

const field =
  'mt-1 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900';

export default function Settings() {
  const { t } = useTranslation();
  const { user, logout, refresh } = useAuth();
  const { setLanguage } = useLanguage();
  const { isOnline } = useOffline();
  const queryClient = useQueryClient();

  const [name, setName] = useState(user?.name ?? '');
  const [language, setPreferredLanguage] = useState(user?.language ?? 'en');
  const [notifications, setNotifications] = useState<NotificationPreferences>(
    user?.notifications ?? { email: true, sms: false },
  );
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState('');

  const stats = useQuery({ queryKey: ['registry', 'stats'], queryFn: () => registryApi.stats() });

  const saveProfile = useMutation({
    mutationFn: () => authApi.updateProfile({ name: name.trim(), language, notifications }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(['auth', 'me'], updated);
      // Apply the language immediately rather than on next load.
      if (isLanguage(updated.language)) setLanguage(updated.language);
      await refresh();
    },
  });

  const changePassword = useMutation({
    mutationFn: () => authApi.changePassword({ currentPassword, newPassword }),
    onSuccess: () => {
      setCurrentPassword('');
      setNewPassword('');
    },
  });

  const exportData = useMutation({
    mutationFn: () => authApi.exportData(),
    onSuccess: (data) => {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `aushadhcheck-my-data-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    },
  });

  const deleteAccount = useMutation({
    mutationFn: () => authApi.deleteAccount(deletePassword),
    onSuccess: async () => {
      await logout();
      window.location.assign('/');
    },
  });

  const passwordAssessment = assessPassword(newPassword);
  const notificationsOff = !notifications.email && !notifications.sms;

  return (
    <div className="mx-auto max-w-2xl space-y-4 px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('settings.title')}</h1>

      {/* Profile */}
      <Card>
        <CardTitle>{t('settings.profile.title')}</CardTitle>
        <form
          className="mt-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (notificationsOff) return;
            saveProfile.mutate();
          }}
        >
          <label className="block">
            <span className="text-sm font-medium text-slate-800">{t('settings.profile.name')}</span>
            <input
              value={name}
              onChange={(event) => {
                setName(event.target.value);
              }}
              autoComplete="name"
              className={field}
            />
          </label>

          <label className="mt-4 block">
            <span className="text-sm font-medium text-slate-800">
              {t('settings.profile.email')}
            </span>
            {/* Changing an email is an account-takeover path; it needs a
                verification flow, not a text box. */}
            <input value={user?.email ?? ''} readOnly disabled className={`${field} bg-slate-50`} />
            <span className="mt-1 block text-xs text-slate-500">
              {t('settings.profile.emailNote')}
            </span>
          </label>

          <label className="mt-4 block">
            <span className="text-sm font-medium text-slate-800">
              {t('settings.profile.language')}
            </span>
            <select
              value={language}
              onChange={(event) => {
                setPreferredLanguage(event.target.value);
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

          <div className="mt-5 border-t border-slate-100 pt-4">
            <h3 className="text-sm font-semibold text-brand-900">
              {t('settings.notifications.title')}
            </h3>
            <p className="mt-1 text-sm text-slate-600">{t('settings.notifications.lead')}</p>

            <label className="mt-3 flex items-center gap-3 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={notifications.email}
                onChange={(event) => {
                  setNotifications((current) => ({ ...current, email: event.target.checked }));
                }}
                className="size-4"
              />
              {t('settings.notifications.email')}
            </label>
            <label className="mt-2 flex items-center gap-3 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={notifications.sms}
                onChange={(event) => {
                  setNotifications((current) => ({ ...current, sms: event.target.checked }));
                }}
                className="size-4"
              />
              {t('settings.notifications.sms')}
            </label>

            {/* Turning every channel off silently disables the backward channel,
                which is the reason the account exists. */}
            {notificationsOff && (
              <p role="alert" className="mt-2 text-sm text-danger">
                {t('settings.notifications.atLeastOne')}
              </p>
            )}
          </div>

          {saveProfile.isError && (
            <p role="alert" className="mt-4 text-sm text-danger">
              {t('settings.error')}
            </p>
          )}

          <Button type="submit" className="mt-5" disabled={saveProfile.isPending}>
            {saveProfile.isPending
              ? t('settings.profile.saving')
              : saveProfile.isSuccess
                ? t('settings.profile.saved')
                : t('settings.profile.save')}
          </Button>
        </form>
      </Card>

      {/* Pharmacist-only details */}
      {user?.pharmacy && (
        <Card>
          <CardTitle>{t('settings.pharmacy.title')}</CardTitle>
          <dl className="mt-3 divide-y divide-slate-100">
            {[
              [t('settings.pharmacy.name'), user.pharmacy.name],
              [t('settings.pharmacy.license'), user.pharmacy.licenseNumber],
              [t('settings.pharmacy.address'), user.pharmacy.address],
            ].map(([label, value]) => (
              <div key={label} className="grid gap-0.5 py-2.5 sm:grid-cols-[12rem_1fr]">
                <dt className="text-sm text-slate-500">{label}</dt>
                <dd className="text-sm font-medium text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}

      {/* Password */}
      <Card>
        <CardTitle>{t('settings.password.title')}</CardTitle>
        <form
          className="mt-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!passwordAssessment.acceptable || currentPassword === '') return;
            changePassword.mutate();
          }}
        >
          <label className="block">
            <span className="text-sm font-medium text-slate-800">
              {t('settings.password.current')}
            </span>
            <input
              type="password"
              value={currentPassword}
              onChange={(event) => {
                setCurrentPassword(event.target.value);
              }}
              autoComplete="current-password"
              className={field}
            />
          </label>

          <label className="mt-4 block">
            <span className="text-sm font-medium text-slate-800">
              {t('settings.password.next')}
            </span>
            <input
              type="password"
              value={newPassword}
              onChange={(event) => {
                setNewPassword(event.target.value);
              }}
              autoComplete="new-password"
              className={field}
            />
            <span className="mt-1 block text-xs text-slate-500">
              {t('auth.register.passwordHint', { min: MIN_PASSWORD_LENGTH })}
            </span>
          </label>

          {changePassword.isError && (
            <p role="alert" className="mt-4 text-sm text-danger">
              {changePassword.error instanceof ApiError && changePassword.error.status === 401
                ? t('settings.password.wrongCurrent')
                : t('settings.error')}
            </p>
          )}
          {changePassword.isSuccess && (
            <p className="mt-4 text-sm text-slate-700">{t('settings.password.changed')}</p>
          )}

          <Button type="submit" className="mt-5" disabled={changePassword.isPending}>
            {changePassword.isPending
              ? t('settings.password.submitting')
              : t('settings.password.submit')}
          </Button>
        </form>
      </Card>

      {/* Offline */}
      <Card>
        <CardTitle>{t('settings.offline.title')}</CardTitle>
        <p className="mt-3 flex items-center gap-2 text-sm text-slate-700">
          {isOnline ? (
            <Wifi aria-hidden className="size-4 text-slate-500" />
          ) : (
            <WifiOff aria-hidden className="size-4 text-verdict-no-alert" />
          )}
          {isOnline ? t('settings.offline.online') : t('settings.offline.offlineNow')}
        </p>
        {/* Honest rather than a fake "cache up to date" line. */}
        <p className="mt-2 text-xs text-slate-500">{t('settings.offline.cacheNote')}</p>
      </Card>

      {/* DPDP: export and deletion */}
      <Card>
        <CardTitle>{t('settings.data.title')}</CardTitle>
        <p className="mt-2 text-sm text-slate-600">{t('settings.data.lead')}</p>

        <Button
          variant="secondary"
          className="mt-4"
          disabled={exportData.isPending}
          onClick={() => {
            exportData.mutate();
          }}
        >
          <Download aria-hidden className="size-4" />
          {exportData.isPending ? t('settings.data.exporting') : t('settings.data.export')}
        </Button>
        <p className="mt-2 text-xs text-slate-500">{t('settings.data.exportNote')}</p>

        <div className="mt-6 border-t border-slate-100 pt-4">
          {!deleteOpen ? (
            <Button
              variant="danger"
              onClick={() => {
                setDeleteOpen(true);
              }}
            >
              <Trash2 aria-hidden className="size-4" />
              {t('settings.data.delete')}
            </Button>
          ) : (
            <div className="rounded-lg border border-verdict-recalled-border bg-verdict-recalled-bg p-4">
              <p className="text-sm text-slate-800">{t('settings.data.deleteLead')}</p>

              <label className="mt-3 block">
                <span className="text-sm font-medium text-slate-800">
                  {t('settings.data.deletePassword')}
                </span>
                <input
                  type="password"
                  value={deletePassword}
                  onChange={(event) => {
                    setDeletePassword(event.target.value);
                  }}
                  autoComplete="current-password"
                  className={field}
                />
              </label>

              {deleteAccount.isError && (
                <p role="alert" className="mt-3 text-sm text-danger">
                  {t('settings.error')}
                </p>
              )}

              <div className="mt-4 flex flex-wrap gap-2">
                <Button
                  variant="danger"
                  disabled={deletePassword === '' || deleteAccount.isPending}
                  onClick={() => {
                    deleteAccount.mutate();
                  }}
                >
                  {deleteAccount.isPending
                    ? t('settings.data.deleting')
                    : t('settings.data.deleteConfirm')}
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setDeleteOpen(false);
                    setDeletePassword('');
                  }}
                >
                  {t('settings.data.deleteCancel')}
                </Button>
              </div>
            </div>
          )}
        </div>
      </Card>

      {/* Version info */}
      <Card>
        <CardTitle>{t('settings.about.title')}</CardTitle>
        <dl className="mt-3 divide-y divide-slate-100">
          <div className="grid gap-0.5 py-2.5 sm:grid-cols-[12rem_1fr]">
            <dt className="text-sm text-slate-500">{t('settings.about.version')}</dt>
            <dd className="text-sm font-medium text-slate-900">0.1.0</dd>
          </div>
          <div className="grid gap-0.5 py-2.5 sm:grid-cols-[12rem_1fr]">
            <dt className="text-sm text-slate-500">{t('settings.about.registry')}</dt>
            <dd className="text-sm font-medium text-slate-900">
              {stats.data ? formatDate(stats.data.registryUpdatedAt) : '—'}
            </dd>
          </div>
        </dl>
      </Card>
    </div>
  );
}
