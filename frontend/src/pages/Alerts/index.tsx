// P9 — Alerts · /alerts
//
// The backward channel, made visible. Every row here is a batch this user
// checked in the past that CDSCO has since flagged — the notification that
// exists nowhere else in the Indian recall pathway today.
//
// Reads GET /alerts (owner-filtered server-side) and writes through
// PATCH /alerts/{id}/read and /dismiss. Both mutations invalidate the ['alerts']
// key, which is also what the header bell queries, so the unread badge and this
// list can never disagree.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Bell, ChevronRight, X } from 'lucide-react';
import * as alertsApi from '../../api/alerts';
import type { UserAlert } from '../../api/alerts';
import { Button } from '../../components/ui/Button';
import { Card } from '../../components/ui/Card';
import { useOffline } from '../../contexts/OfflineContext';

type Filter = 'all' | 'unread' | 'read';

function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function Alerts() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { isOnline } = useOffline();
  const [filter, setFilter] = useState<Filter>('all');

  const alerts = useQuery({
    queryKey: ['alerts', 'list'],
    queryFn: () => alertsApi.list(),
  });

  // Invalidating the whole ['alerts'] key rather than just the list: the header
  // bell reads ['alerts', 'unread-count'], and a badge that still shows 1 after
  // the user has read the alert is the kind of small wrongness that makes
  // people stop trusting the notification entirely.
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['alerts'] });

  const markRead = useMutation({
    mutationFn: (id: string) => alertsApi.markRead(id),
    onSuccess: refresh,
  });

  const dismiss = useMutation({
    mutationFn: (id: string) => alertsApi.dismiss(id),
    onSuccess: refresh,
  });

  const markAllRead = useMutation({
    // Sequential, like the bulk delete in P8: a burst against a rate-limited
    // endpoint is a self-inflicted 429. There is no bulk endpoint by design —
    // §5 does not specify one, and fanning out here keeps the server surface
    // smaller.
    mutationFn: async (ids: string[]) => {
      for (const id of ids) await alertsApi.markRead(id);
    },
    onSuccess: refresh,
  });

  const rows = useMemo(() => alerts.data ?? [], [alerts.data]);
  const unread = useMemo(() => rows.filter((row) => !row.read), [rows]);

  const visible = useMemo(() => {
    if (filter === 'unread') return rows.filter((row) => !row.read);
    if (filter === 'read') return rows.filter((row) => row.read);
    return rows;
  }, [filter, rows]);

  const busy = markAllRead.isPending;

  return (
    <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6 sm:py-8">
      <h1 className="text-xl font-semibold text-brand-900">{t('alertsPage.title')}</h1>
      <p className="mt-2 max-w-prose text-sm text-slate-600">{t('alertsPage.lead')}</p>

      <div className="mt-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div
          className="inline-flex rounded-lg border border-slate-200 bg-white p-1"
          role="group"
          aria-label={t('alertsPage.filterLabel')}
        >
          <FilterButton
            label={t('alertsPage.filters.all')}
            active={filter === 'all'}
            onClick={() => {
              setFilter('all');
            }}
          />
          <FilterButton
            label={t('alertsPage.filters.unread')}
            active={filter === 'unread'}
            onClick={() => {
              setFilter('unread');
            }}
          />
          <FilterButton
            label={t('alertsPage.filters.read')}
            active={filter === 'read'}
            onClick={() => {
              setFilter('read');
            }}
          />
        </div>

        <div className="flex items-center gap-3 text-sm text-slate-500">
          <span className="flex items-center gap-2">
            <Bell aria-hidden className="size-4 text-brand-900" />
            {t('alertsPage.unread', { count: unread.length })}
          </span>
          <Button
            variant="secondary"
            size="sm"
            disabled={unread.length === 0 || busy || !isOnline}
            onClick={() => {
              markAllRead.mutate(unread.map((row) => row.id));
            }}
          >
            {busy ? t('alertsPage.markingAll') : t('alertsPage.markAll')}
          </Button>
        </div>
      </div>

      {/* Offline. Stated before the error state: a failed fetch with no network
          is not a server problem, and saying "something went wrong" would send
          the user looking for a fault that isn't there. */}
      {!isOnline && (
        <Card className="mt-6">
          <p className="text-sm text-slate-600">{t('alertsPage.offline')}</p>
        </Card>
      )}

      {isOnline && alerts.isError && (
        <Card className="mt-6">
          <p className="text-sm text-slate-600">{t('alertsPage.error')}</p>
          <Button
            variant="secondary"
            className="mt-4"
            onClick={() => {
              void alerts.refetch();
            }}
          >
            {t('common.retry')}
          </Button>
        </Card>
      )}

      {alerts.isPending && isOnline && (
        <div className="mt-6 space-y-3" role="status" aria-busy="true">
          {[0, 1, 2].map((row) => (
            <div key={row} className="h-28 animate-pulse rounded-xl bg-slate-100" />
          ))}
        </div>
      )}

      {alerts.data && visible.length === 0 && (
        <Card className="mt-6">
          {rows.length === 0 ? (
            <>
              <h2 className="font-semibold text-brand-900">{t('alertsPage.empty.title')}</h2>
              {/* Not a clean bill of health, and worded so it cannot be read as
                  one: nothing has been flagged *yet*, and we keep watching. */}
              <p className="mt-2 max-w-prose text-sm text-slate-600">
                {t('alertsPage.empty.body')}
              </p>
              <Link to="/history" className="mt-4 inline-block">
                <Button variant="secondary">{t('alertsPage.empty.cta')}</Button>
              </Link>
            </>
          ) : (
            <p className="text-sm text-slate-600">{t('alertsPage.emptyFiltered')}</p>
          )}
        </Card>
      )}

      {visible.length > 0 && (
        <ul className="mt-4 flex flex-col gap-3">
          {visible.map((alert) => (
            <AlertRow
              key={alert.id}
              alert={alert}
              disabled={!isOnline}
              onRead={() => {
                if (!alert.read) markRead.mutate(alert.id);
              }}
              onDismiss={() => {
                dismiss.mutate(alert.id);
              }}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

function AlertRow({
  alert,
  disabled,
  onRead,
  onDismiss,
}: {
  alert: UserAlert;
  disabled: boolean;
  onRead: () => void;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const unread = !alert.read;

  return (
    <li
      className={`flex items-start gap-4 rounded-xl border bg-white px-4 py-4 shadow-sm ${
        unread ? 'border-brand-100' : 'border-slate-200'
      }`}
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-verdict-recalled-bg text-verdict-recalled">
        <AlertTriangle aria-hidden className="size-[18px]" />
      </span>

      <div className="flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-slate-800">
            {t('alertsPage.flagged', { drug: alert.drugName })}
          </h2>
          {unread && (
            <span
              className="size-1.5 rounded-full bg-brand-900"
              aria-label={t('alertsPage.unreadMarker')}
            />
          )}
        </div>

        <p className="mt-1 text-sm text-slate-600">
          {t('alertsPage.reason', { reason: alert.nsqReason })}
        </p>

        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-500">
          <span>{t('alertsPage.batch', { batch: alert.batchNumber })}</span>
          <span>{alert.manufacturer}</span>
          <span>{formatDateTime(alert.notifiedAt)}</span>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-4 text-xs">
          {/* The registry record, with its source document — the user can check
              our claim against the original CDSCO publication (Invariant I7). */}
          <Link
            to={`/batch/${alert.batchId}`}
            onClick={onRead}
            className="inline-flex items-center gap-1 text-info underline underline-offset-2 hover:no-underline"
          >
            {t('alertsPage.viewRecord')}
            <ChevronRight aria-hidden className="size-3" />
          </Link>

          {/* Null when the original scan has since been deleted. The alert
              survives that in the API contract, so the link has to cope. */}
          {alert.scanId && (
            <Link
              to={`/scan/result/${alert.scanId}`}
              onClick={onRead}
              className="inline-flex items-center gap-1 text-info underline underline-offset-2 hover:no-underline"
            >
              {t('alertsPage.viewScan')}
              <ChevronRight aria-hidden className="size-3" />
            </Link>
          )}

          {unread && (
            <button
              type="button"
              onClick={onRead}
              disabled={disabled}
              className="text-slate-500 underline underline-offset-2 hover:no-underline disabled:cursor-not-allowed disabled:opacity-50"
            >
              {t('alertsPage.markRead')}
            </button>
          )}
        </div>
      </div>

      <button
        type="button"
        onClick={onDismiss}
        disabled={disabled}
        aria-label={t('alertsPage.dismiss')}
        className="shrink-0 rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-50 hover:text-slate-600 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <X aria-hidden className="size-4" />
      </button>
    </li>
  );
}

function FilterButton({
  label,
  active,
  onClick,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`rounded-md px-4 py-1.5 text-sm font-medium transition-colors ${
        active ? 'bg-brand-900 text-white' : 'text-slate-500 hover:text-slate-700'
      }`}
    >
      {label}
    </button>
  );
}
