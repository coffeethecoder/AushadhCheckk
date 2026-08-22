// P9 — /alerts
// Full implementation. See docs/AushadhCheck_Work_Breakdown.md §8 for spec.
//
// NOTE: this is currently on local mock data (ALERTS below), same pattern
// as BatchDetail before its API/i18n wiring. Swap to useQuery + api/alerts.ts
// and add i18n keys once those are finalized — see TODOs.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, RefreshCcw, Bell, ChevronRight } from 'lucide-react';
import TabButton from './TabButton';

/**
 * Color/token discipline (index.css, Invariant I2):
 * - 'recall'  → this IS a verdict (a published CDSCO alert matched a batch
 *               the user scanned), so it uses the verdict-recalled tokens,
 *               same as the batch check screens. Nothing else here is a
 *               verdict.
 * - 'caution' → app-generated reminders (e.g. expiry) that are NOT a formal
 *               verdict, so they intentionally do NOT borrow verdict-no-alert
 *               — that token means "no published alert found," a distinct
 *               claim. Plain amber keeps that distinction visible.
 * - 'update'  → informational/process events (sync completed, re-checked).
 *               Never styled as a success/checkmark state — a re-check
 *               completing is not a safety claim, so no green, no tick icon.
 */

type Severity = 'recall' | 'caution' | 'update';

interface AlertItem {
  id: string;
  severity: Severity;
  title: string;
  description: string;
  batchNo?: string;
  timestamp: string;
  read: boolean;
}

const ALERTS: AlertItem[] = [
  {
    id: 'a1',
    severity: 'recall',
    title: 'New recall for Amoxicillin 500mg',
    description: 'Reason: Failed dissolution test',
    batchNo: 'AM00478',
    timestamp: '12 May 2026, 09:30 AM',
    read: false,
  },
  {
    id: 'a2',
    severity: 'update',
    title: 'Re-check completed',
    description: 'This batch was re-checked against the latest CDSCO registry data.',
    batchNo: 'BTX1234',
    timestamp: '12 May 2026, 08:15 AM',
    read: false,
  },
  {
    id: 'a3',
    severity: 'update',
    title: 'Registry sync completed',
    description: 'New data from the CDSCO recall registry has been synced.',
    timestamp: '11 May 2026, 07:00 PM',
    read: true,
  },
  {
    id: 'a4',
    severity: 'caution',
    title: 'Batch nearing expiry',
    description: 'Ibuprofen 400mg (Batch: IBU5678) expires in 14 days.',
    batchNo: 'IBU5678',
    timestamp: '10 May 2026, 11:20 AM',
    read: true,
  },
];

type NonVerdictSeverity = Exclude<Severity, 'recall'>;

interface NonVerdictMeta {
  icon: typeof AlertTriangle;
  iconClass: string;
  badgeClass: string;
  label: string;
}

const NON_VERDICT_META: Record<NonVerdictSeverity, NonVerdictMeta> = {
  caution: {
    icon: AlertTriangle,
    iconClass: 'bg-amber-50 text-amber-600',
    badgeClass: 'bg-amber-50 text-amber-700',
    label: 'Caution',
  },
  update: {
    icon: RefreshCcw,
    iconClass: 'bg-info/10 text-info',
    badgeClass: 'bg-info/10 text-info',
    label: 'Update',
  },
};

type Tab = 'all' | 'recalls';

export default function Alerts() {
  const [alerts, setAlerts] = useState<AlertItem[]>(ALERTS);
  const [tab, setTab] = useState<Tab>('all');

  const visibleAlerts = useMemo(() => {
    if (tab === 'all') return alerts;
    return alerts.filter((a) => a.severity === 'recall');
  }, [tab, alerts]);

  const unreadCount = useMemo(() => alerts.filter((a) => !a.read).length, [alerts]);

  function markAllRead() {
    // TODO(api-integration): PATCH /alerts/read-all once that endpoint
    // exists, then reconcile with server response instead of trusting
    // optimistic local state.
    setAlerts((prev) => prev.map((a) => ({ ...a, read: true })));
  }

  function markOneRead(id: string) {
    setAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, read: true } : a)));
    // TODO(api-integration): call alertsApi.markRead(id) and invalidate the
    // alerts query once wired to react-query.
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P9</p>
      <h1 className="mt-1 text-xl font-semibold text-brand-900">Alerts</h1>
      <p className="mt-2 text-sm text-slate-600">
        Recalls and verification activity for medicines you've scanned or saved.
      </p>

      {/* Tabs + summary */}
      <div className="mt-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          <TabButton label="All" active={tab === 'all'} onClick={() => setTab('all')} />
          <TabButton label="Recalls only" active={tab === 'recalls'} onClick={() => setTab('recalls')} />
        </div>

        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Bell size={16} className="text-brand-600" aria-hidden="true" />
          <span>
            <span className="font-semibold text-slate-700">{unreadCount}</span> unread
          </span>
          <button
            type="button"
            onClick={markAllRead}
            disabled={unreadCount === 0}
            className="ml-2 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Mark all as read
          </button>
        </div>
      </div>

      {/* Alert list */}
      <div className="mt-4 flex flex-col gap-3">
        {visibleAlerts.length === 0 && (
          <div className="rounded-xl border border-slate-200 bg-white px-4 py-10 text-center text-sm text-slate-400">
            No alerts in this view right now.
          </div>
        )}

        {visibleAlerts.map((alert) => {
          const rowClass = `flex items-start gap-4 rounded-xl border bg-white px-4 py-4 text-left shadow-sm transition-shadow hover:shadow-md ${
            alert.read ? 'border-slate-200' : 'border-brand-100'
          }`;

          const rowContent = (
            <>
              {alert.severity === 'recall' ? (
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-verdict-recalled-bg text-verdict-recalled">
                  <AlertTriangle size={18} aria-hidden="true" />
                </span>
              ) : (
                <span
                  className={`grid h-10 w-10 shrink-0 place-items-center rounded-full ${NON_VERDICT_META[alert.severity].iconClass}`}
                >
                  {(() => {
                    const Icon = NON_VERDICT_META[alert.severity].icon;
                    return <Icon size={18} aria-hidden="true" />;
                  })()}
                </span>
              )}

              <div className="flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-slate-800">{alert.title}</h3>
                  {alert.severity === 'recall' ? (
                    <span className="rounded-full bg-verdict-recalled-bg px-2 py-0.5 text-[11px] font-medium text-verdict-recalled">
                      Recall
                    </span>
                  ) : (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${NON_VERDICT_META[alert.severity].badgeClass}`}
                    >
                      {NON_VERDICT_META[alert.severity].label}
                    </span>
                  )}
                  {!alert.read && <span className="h-1.5 w-1.5 rounded-full bg-brand-600" aria-label="Unread" />}
                </div>
                <p className="mt-1 text-sm text-slate-500">{alert.description}</p>
                <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                  {alert.batchNo && <span>Batch No: {alert.batchNo}</span>}
                  <span>{alert.timestamp}</span>
                </div>
              </div>

              <ChevronRight size={18} className="mt-1 shrink-0 text-slate-300" aria-hidden="true" />
            </>
          );

          // Recall alerts with a batch number are navigable to the citable
          // BatchDetail record (I7). Everything else just marks itself read.
          if (alert.batchNo) {
            return (
              <Link
                key={alert.id}
                to={`/batch/${alert.batchNo}`}
                onClick={() => {
                  if (!alert.read) markOneRead(alert.id);
                }}
                className={rowClass}
              >
                {rowContent}
              </Link>
            );
          }

          return (
            <button
              key={alert.id}
              type="button"
              onClick={() => {
                if (!alert.read) markOneRead(alert.id);
              }}
              className={rowClass}
            >
              {rowContent}
            </button>
          );
        })}
      </div>
    </div>
  );
}