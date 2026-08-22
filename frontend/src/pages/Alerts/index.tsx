// pages/Alerts/index.tsx
// P9 — /alerts
// See docs/AushadhCheck_Work_Breakdown.md §8 for full spec.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Bell, ChevronRight, X } from 'lucide-react';

// Mirrors the `alerts` collection status enum from §3/L2. 'pending' means
// not yet delivered to the user (e.g. queued for the next notification
// batch) — not shown in this list, since it isn't a notification the user
// has received yet.
type AlertStatus = 'pending' | 'sent' | 'read' | 'dismissed';

interface AlertItem {
  id: string;
  scanId: string;
  batchRecordId: string;
  status: AlertStatus;
  createdAt: string;
  // Enriched fields — see ASSUMPTION above.
  drugName: string;
  batchNumber: string;
  nsqReason: string;
}

const MOCK_ALERTS: AlertItem[] = [
  {
    id: 'a1',
    scanId: 's101',
    batchRecordId: 'b1',
    status: 'sent',
    createdAt: '2026-05-12T09:30:00Z',
    drugName: 'Amoxicillin 500mg',
    batchNumber: 'AM00478',
    nsqReason: 'Failed dissolution test',
  },
  {
    id: 'a2',
    scanId: 's087',
    batchRecordId: 'b2',
    status: 'sent',
    createdAt: '2026-05-10T14:05:00Z',
    drugName: 'Cefixime 200mg',
    batchNumber: 'CFX2201',
    nsqReason: 'Assay out of specification',
  },
  {
    id: 'a3',
    scanId: 's042',
    batchRecordId: 'b3',
    status: 'read',
    createdAt: '2026-04-22T11:15:00Z',
    drugName: 'Ibuprofen 400mg',
    batchNumber: 'IBU5678',
    nsqReason: 'Label claim mismatch',
  },
];

type Filter = 'all' | 'unread' | 'read';

function isUnread(status: AlertStatus): boolean {
  return status === 'sent';
}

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
  const [alerts, setAlerts] = useState<AlertItem[]>(MOCK_ALERTS);
  const [filter, setFilter] = useState<Filter>('all');

  // Dismissed alerts drop out of the list entirely — §8 only specifies a
  // read/unread filter, not a dismissed view, so dismissal is treated as
  // "remove from my list" rather than a third visible state.
  const active = useMemo(() => alerts.filter((a) => a.status !== 'dismissed'), [alerts]);

  // Unread-first, per spec — sort before filtering so "all" always shows
  // unread at the top regardless of createdAt order.
  const sorted = useMemo(
    () =>
      [...active].sort((a, b) => {
        const aUnread = isUnread(a.status) ? 0 : 1;
        const bUnread = isUnread(b.status) ? 0 : 1;
        if (aUnread !== bUnread) return aUnread - bUnread;
        return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
      }),
    [active],
  );

  const visible = useMemo(() => {
    if (filter === 'unread') return sorted.filter((a) => isUnread(a.status));
    if (filter === 'read') return sorted.filter((a) => a.status === 'read');
    return sorted;
  }, [filter, sorted]);

  const unreadCount = useMemo(() => active.filter((a) => isUnread(a.status)).length, [active]);

  function markRead(id: string) {
    // TODO(api-integration): PATCH /alerts/{id}/read
    setAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, status: 'read' } : a)));
  }

  function dismiss(id: string) {
    // TODO(api-integration): PATCH /alerts/{id}/dismiss
    setAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, status: 'dismissed' } : a)));
  }

  function markAllRead() {
    // TODO(api-integration): no bulk endpoint in §5 — fan out over
    // markRead per alert once wired to react-query, same as here.
    setAlerts((prev) => prev.map((a) => (isUnread(a.status) ? { ...a, status: 'read' } : a)));
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P9</p>
      <h1 className="mt-1 text-xl font-semibold text-brand-900">Alerts</h1>
      <p className="mt-2 text-sm text-slate-600">
        Batches you've scanned before that have since been flagged in a CDSCO alert.
      </p>

      <div className="mt-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          <FilterButton label="All" active={filter === 'all'} onClick={() => setFilter('all')} />
          <FilterButton
            label="Unread"
            active={filter === 'unread'}
            onClick={() => setFilter('unread')}
          />
          <FilterButton label="Read" active={filter === 'read'} onClick={() => setFilter('read')} />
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

      {/* TODO(api-integration): loading skeleton + error state go here,
          before the empty-state check, once this reads from useQuery. */}
      <div className="mt-4 flex flex-col gap-3">
        {visible.length === 0 && (
          <div className="rounded-xl border border-slate-200 bg-white px-4 py-10 text-center text-sm text-slate-400">
            {active.length === 0 ? (
              <>
                No alerts yet. Every batch you scan is checked again automatically whenever CDSCO
                publishes new data — if one is ever flagged, it'll show up here, even months later.
              </>
            ) : (
              'Nothing in this view right now.'
            )}
          </div>
        )}

        {visible.map((alert) => {
          const unread = isUnread(alert.status);
          return (
            <div
              key={alert.id}
              className={`flex items-start gap-4 rounded-xl border bg-white px-4 py-4 shadow-sm ${
                unread ? 'border-brand-100' : 'border-slate-200'
              }`}
            >
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-verdict-recalled-bg text-verdict-recalled">
                <AlertTriangle size={18} aria-hidden="true" />
              </span>

              <div className="flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-slate-800">
                    {alert.drugName} — now flagged
                  </h3>
                  {unread && (
                    <span className="h-1.5 w-1.5 rounded-full bg-brand-600" aria-label="Unread" />
                  )}
                </div>
                <p className="mt-1 text-sm text-slate-500">Reason: {alert.nsqReason}</p>
                <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                  <span>Batch No: {alert.batchNumber}</span>
                  <span>{formatDateTime(alert.createdAt)}</span>
                </div>

                {/* Both links required by §8 — the batch record and the
                    original scan are two different destinations. */}
                <div className="mt-3 flex flex-wrap items-center gap-4 text-xs">
                  <Link
                    to={`/batch/${alert.batchRecordId}`}
                    onClick={() => unread && markRead(alert.id)}
                    className="inline-flex items-center gap-1 text-info underline underline-offset-2 hover:no-underline"
                  >
                    View batch record
                    <ChevronRight size={12} aria-hidden="true" />
                  </Link>
                  <Link
                    to={`/scan/result/${alert.scanId}`}
                    onClick={() => unread && markRead(alert.id)}
                    className="inline-flex items-center gap-1 text-info underline underline-offset-2 hover:no-underline"
                  >
                    View your original scan
                    <ChevronRight size={12} aria-hidden="true" />
                  </Link>
                </div>
              </div>

              <button
                type="button"
                onClick={() => dismiss(alert.id)}
                aria-label="Dismiss alert"
                className="shrink-0 rounded-lg p-1.5 text-slate-400 hover:bg-slate-50 hover:text-slate-600"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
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
      className={`rounded-md px-4 py-1.5 text-sm font-medium transition-colors ${
        active ? 'bg-brand-600 text-white' : 'text-slate-500 hover:text-slate-700'
      }`}
    >
      {label}
    </button>
  );
}
