// P18 — /admin/ingest-runs
// Placeholder. See docs/AushadhCheck_Work_Breakdown.md §8 for the full spec.
// export default function IngestRuns() {
//   return (
//     <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
//       <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P18</p>
//       <h1 className="mt-1 text-xl font-semibold text-brand-900">IngestRuns</h1>
//       <p className="mt-2 text-sm text-slate-600">Not implemented yet.</p>
//     </div>
//   );
// }
import React, { useState, useMemo } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Search,
  RotateCw,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Clock,
  FileWarning,
  ChevronDown,
  Sparkles,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

/* ---------------------------------------------------------------
   Tokens — pulled from the AushadhCheck brand (navy hero, clean
   white surfaces) plus a monospace register for the audit data
   itself. The signature move: every quantity that came out of a
   parse (rows, durations, counts) renders in mono, everything
   editorial/navigational renders in the system sans. The page
   should read like a ledger, not a dashboard.
------------------------------------------------------------------*/
const c = {
  navy: '#0f2942',
  navyDeep: '#0a1f33',
  navyLine: '#1d3a56',
  ink: '#152233',
  body: '#44515f',
  muted: '#7b8794',
  faint: '#a8b2bc',
  border: '#e3e7ec',
  borderSoft: '#eef1f4',
  bg: '#f6f7f9',
  panel: '#ffffff',
  success: '#0f6b3f',
  successBg: '#e4f5ec',
  successBorder: '#bfe6d2',
  warning: '#94590a',
  warningBg: '#fdf1de',
  warningBorder: '#f2d9ad',
  danger: '#a3241f',
  dangerBg: '#fbe9e8',
  dangerBorder: '#f0c7c4',
  accent: '#1d4ed8',
  accentBg: '#eaf0fe',
};

const mono: React.CSSProperties = {
  fontFamily: "ui-monospace, SFMono-Regular, 'JetBrains Mono', Menlo, Consolas, monospace",
};
const sans: React.CSSProperties = {
  fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif",
};

/* ---------------------------------------------------------------
   Types
------------------------------------------------------------------*/
type RunStatus = 'completed' | 'completed_with_errors' | 'failed' | 'processing';
type PdfStatus = 'committed' | 'partial' | 'failed' | 're_running';

interface ErrorLogEntry {
  time: string;
  scope: string;
  message: string;
  severity: 'warning' | 'error';
}

interface PdfBreakdown {
  id: string;
  filename: string;
  sourceAlert: string;
  status: PdfStatus;
  rowsCommitted: number;
  rowsQueued: number;
  rowsRejected: number;
  llmFallback: boolean;
  durationSec: number;
  errors: ErrorLogEntry[];
}

interface IngestRun {
  id: string;
  date: string;
  time: string;
  status: RunStatus;
  pdfsProcessed: number;
  rowsCommitted: number;
  rowsQueued: number;
  rowsRejected: number;
  durationMin: number;
  llmFallback: boolean;
  triggeredBy: string;
  pdfs: PdfBreakdown[];
}

/* ---------------------------------------------------------------
   Mock data — shaped like real CDSCO alert ingest batches
------------------------------------------------------------------*/
const seedRuns: IngestRun[] = [
  {
    id: 'run_2026_08_12_01',
    date: '12 Aug 2026',
    time: '03:10 IST',
    status: 'completed_with_errors',
    pdfsProcessed: 6,
    rowsCommitted: 412,
    rowsQueued: 18,
    rowsRejected: 7,
    durationMin: 14,
    llmFallback: true,
    triggeredBy: 'Scheduled — nightly',
    pdfs: [
      {
        id: 'pdf_1',
        filename: 'CDSCO_Alert_Aug_2026_Batch03.pdf',
        sourceAlert: 'Drug Alert No. 41/2026 — Karnataka SDCO',
        status: 'committed',
        rowsCommitted: 118,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 96,
        errors: [],
      },
      {
        id: 'pdf_2',
        filename: 'CDSCO_Alert_Aug_2026_Batch04.pdf',
        sourceAlert: 'Drug Alert No. 42/2026 — Maharashtra FDA',
        status: 'partial',
        rowsCommitted: 74,
        rowsQueued: 18,
        rowsRejected: 4,
        llmFallback: true,
        durationSec: 211,
        errors: [
          {
            time: '03:14:02',
            scope: 'Page 4, Row 12',
            message:
              'Batch number column unreadable at scan resolution (312 dpi) — routed to LLM fallback, low confidence (61%), queued for review.',
            severity: 'warning',
          },
          {
            time: '03:14:41',
            scope: 'Page 6, Row 3',
            message:
              "Manufacturer name did not match registry ('Ind-Swift Ltd' vs 'Ind Swift Laboratories Ltd') — rejected, needs manual mapping.",
            severity: 'error',
          },
        ],
      },
      {
        id: 'pdf_3',
        filename: 'CDSCO_Alert_Aug_2026_Batch05.pdf',
        sourceAlert: 'Drug Alert No. 43/2026 — Gujarat FDCA',
        status: 'committed',
        rowsCommitted: 92,
        rowsQueued: 0,
        rowsRejected: 1,
        llmFallback: false,
        durationSec: 88,
        errors: [
          {
            time: '03:16:55',
            scope: 'Page 2, Row 19',
            message: 'Duplicate batch record — collides with existing row BR-88213, kept latest.',
            severity: 'warning',
          },
        ],
      },
      {
        id: 'pdf_4',
        filename: 'CDSCO_Alert_Aug_2026_Batch06.pdf',
        sourceAlert: 'Drug Alert No. 44/2026 — Tamil Nadu FDA',
        status: 'failed',
        rowsCommitted: 0,
        rowsQueued: 0,
        rowsRejected: 2,
        llmFallback: true,
        durationSec: 340,
        errors: [
          {
            time: '03:19:10',
            scope: 'Page 1',
            message:
              'Table extraction failed — source PDF is a flattened scan with no embedded text layer, OCR confidence below 40% threshold on all pages.',
            severity: 'error',
          },
          {
            time: '03:22:50',
            scope: 'Pipeline',
            message: 'LLM fallback exhausted 3 retries — run marked failed for this file.',
            severity: 'error',
          },
        ],
      },
      {
        id: 'pdf_5',
        filename: 'CDSCO_Alert_Aug_2026_Batch07.pdf',
        sourceAlert: 'Drug Alert No. 45/2026 — Delhi DCO',
        status: 'committed',
        rowsCommitted: 64,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 71,
        errors: [],
      },
      {
        id: 'pdf_6',
        filename: 'CDSCO_Alert_Aug_2026_Batch08.pdf',
        sourceAlert: 'Drug Alert No. 46/2026 — Punjab SDCO',
        status: 'committed',
        rowsCommitted: 64,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 65,
        errors: [],
      },
    ],
  },
  {
    id: 'run_2026_08_11_01',
    date: '11 Aug 2026',
    time: '03:08 IST',
    status: 'completed',
    pdfsProcessed: 5,
    rowsCommitted: 388,
    rowsQueued: 0,
    rowsRejected: 0,
    durationMin: 9,
    llmFallback: false,
    triggeredBy: 'Scheduled — nightly',
    pdfs: [
      {
        id: 'pdf_a',
        filename: 'CDSCO_Alert_Aug_2026_Batch01.pdf',
        sourceAlert: 'Drug Alert No. 39/2026 — Uttar Pradesh FDA',
        status: 'committed',
        rowsCommitted: 88,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 61,
        errors: [],
      },
      {
        id: 'pdf_b',
        filename: 'CDSCO_Alert_Aug_2026_Batch02.pdf',
        sourceAlert: 'Drug Alert No. 40/2026 — West Bengal DCO',
        status: 'committed',
        rowsCommitted: 300,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 132,
        errors: [],
      },
    ],
  },
  {
    id: 'run_2026_08_10_01',
    date: '10 Aug 2026',
    time: '14:22 IST',
    status: 'failed',
    pdfsProcessed: 1,
    rowsCommitted: 0,
    rowsQueued: 0,
    rowsRejected: 0,
    durationMin: 2,
    llmFallback: true,
    triggeredBy: 'Manual — A. Bhatt',
    pdfs: [
      {
        id: 'pdf_c',
        filename: 'Kerala_DCO_special_bulletin_10Aug.pdf',
        sourceAlert: 'Special bulletin — Kerala DCO (unscheduled)',
        status: 'failed',
        rowsCommitted: 0,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: true,
        durationSec: 118,
        errors: [
          {
            time: '14:23:40',
            scope: 'Pipeline',
            message:
              'Source file is not a CDSCO-formatted alert — layout parser could not locate a batch table on any page.',
            severity: 'error',
          },
        ],
      },
    ],
  },
  {
    id: 'run_2026_08_09_01',
    date: '9 Aug 2026',
    time: '03:11 IST',
    status: 'completed',
    pdfsProcessed: 4,
    rowsCommitted: 301,
    rowsQueued: 0,
    rowsRejected: 0,
    durationMin: 7,
    llmFallback: false,
    triggeredBy: 'Scheduled — nightly',
    pdfs: [
      {
        id: 'pdf_d',
        filename: 'CDSCO_Alert_Jul_2026_Batch28.pdf',
        sourceAlert: 'Drug Alert No. 37/2026 — Rajasthan DCO',
        status: 'committed',
        rowsCommitted: 151,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 74,
        errors: [],
      },
      {
        id: 'pdf_e',
        filename: 'CDSCO_Alert_Jul_2026_Batch29.pdf',
        sourceAlert: 'Drug Alert No. 38/2026 — Haryana FDA',
        status: 'committed',
        rowsCommitted: 150,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 69,
        errors: [],
      },
    ],
  },
  {
    id: 'run_2026_08_08_01',
    date: '8 Aug 2026',
    time: '03:09 IST',
    status: 'completed_with_errors',
    pdfsProcessed: 3,
    rowsCommitted: 210,
    rowsQueued: 6,
    rowsRejected: 2,
    durationMin: 6,
    llmFallback: true,
    triggeredBy: 'Scheduled — nightly',
    pdfs: [
      {
        id: 'pdf_f',
        filename: 'CDSCO_Alert_Jul_2026_Batch25.pdf',
        sourceAlert: 'Drug Alert No. 35/2026 — Andhra Pradesh DCA',
        status: 'committed',
        rowsCommitted: 140,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 58,
        errors: [],
      },
      {
        id: 'pdf_g',
        filename: 'CDSCO_Alert_Jul_2026_Batch26.pdf',
        sourceAlert: 'Drug Alert No. 36/2026 — Odisha DCO',
        status: 'partial',
        rowsCommitted: 70,
        rowsQueued: 6,
        rowsRejected: 2,
        llmFallback: true,
        durationSec: 190,
        errors: [
          {
            time: '03:12:04',
            scope: 'Page 3, Row 8',
            message:
              "Expiry date ambiguous ('06/27' — could be Jun 2027 or day/month) — queued for reviewer confirmation.",
            severity: 'warning',
          },
        ],
      },
    ],
  },
  {
    id: 'run_2026_08_07_01',
    date: '7 Aug 2026',
    time: '03:07 IST',
    status: 'completed',
    pdfsProcessed: 5,
    rowsCommitted: 349,
    rowsQueued: 0,
    rowsRejected: 0,
    durationMin: 8,
    llmFallback: false,
    triggeredBy: 'Scheduled — nightly',
    pdfs: [
      {
        id: 'pdf_h',
        filename: 'CDSCO_Alert_Jul_2026_Batch20.pdf',
        sourceAlert: 'Drug Alert No. 33/2026 — Bihar SDCO',
        status: 'committed',
        rowsCommitted: 349,
        rowsQueued: 0,
        rowsRejected: 0,
        llmFallback: false,
        durationSec: 210,
        errors: [],
      },
    ],
  },
];

/* ---------------------------------------------------------------
   Small shared bits
------------------------------------------------------------------*/
function RunStatusBadge({ status }: { status: RunStatus }) {
  const map: Record<
    RunStatus,
    { label: string; fg: string; bg: string; bd: string; Icon: LucideIcon }
  > = {
    completed: {
      label: 'Completed',
      fg: c.success,
      bg: c.successBg,
      bd: c.successBorder,
      Icon: CheckCircle2,
    },
    completed_with_errors: {
      label: 'Completed, with errors',
      fg: c.warning,
      bg: c.warningBg,
      bd: c.warningBorder,
      Icon: AlertTriangle,
    },
    failed: { label: 'Failed', fg: c.danger, bg: c.dangerBg, bd: c.dangerBorder, Icon: XCircle },
    processing: { label: 'Processing', fg: c.accent, bg: c.accentBg, bd: '#c8d7fb', Icon: Clock },
  };
  const s = map[status];
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        padding: '3px 9px',
        borderRadius: 999,
        fontSize: 12.5,
        fontWeight: 600,
        color: s.fg,
        background: s.bg,
        border: `1px solid ${s.bd}`,
        whiteSpace: 'nowrap',
      }}
    >
      <s.Icon size={13} strokeWidth={2.4} />
      {s.label}
    </span>
  );
}

function PdfStatusBadge({ status }: { status: PdfStatus }) {
  const map: Record<PdfStatus, { label: string; fg: string; bg: string; bd: string }> = {
    committed: { label: 'Committed', fg: c.success, bg: c.successBg, bd: c.successBorder },
    partial: { label: 'Partial', fg: c.warning, bg: c.warningBg, bd: c.warningBorder },
    failed: { label: 'Failed', fg: c.danger, bg: c.dangerBg, bd: c.dangerBorder },
    re_running: { label: 'Re-running…', fg: c.accent, bg: c.accentBg, bd: '#c8d7fb' },
  };
  const s = map[status];
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        padding: '2px 8px',
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 600,
        color: s.fg,
        background: s.bg,
        border: `1px solid ${s.bd}`,
        whiteSpace: 'nowrap',
      }}
    >
      {s.label}
    </span>
  );
}

function FallbackTag({ on }: { on: boolean }) {
  if (!on) return <span style={{ color: c.faint, fontSize: 12.5, ...mono }}>—</span>;
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        fontSize: 12,
        fontWeight: 600,
        color: '#6d3fae',
        background: '#f2ecfb',
        border: '1px solid #ddccf3',
        padding: '2px 8px',
        borderRadius: 999,
      }}
    >
      <Sparkles size={11} strokeWidth={2.4} />
      LLM fallback
    </span>
  );
}

function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div
      style={{
        background: c.panel,
        border: `1px solid ${c.border}`,
        borderRadius: 10,
        padding: '16px 18px',
        flex: 1,
        minWidth: 150,
      }}
    >
      <div style={{ fontSize: 12.5, color: c.muted, marginBottom: 8 }}>{label}</div>
      <div style={{ fontSize: 26, fontWeight: 700, color: c.ink, ...mono, letterSpacing: -0.5 }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: 12, color: c.faint, marginTop: 4 }}>{sub}</div>}
    </div>
  );
}

/* ---------------------------------------------------------------
   Header — same shell as the public site, admin context swapped in
------------------------------------------------------------------*/
function Header() {
  return (
    <header
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '14px 32px',
        background: c.panel,
        borderBottom: `1px solid ${c.border}`,
        ...sans,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 28 }}>
        <span style={{ fontSize: 18, fontWeight: 700, color: c.ink }}>AushadhCheck</span>
        <span style={{ width: 1, height: 20, background: c.border }} />
        <span style={{ fontSize: 14.5, color: c.muted, fontWeight: 500 }}>Admin</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <span style={{ fontSize: 13.5, color: c.muted }}>Ops console</span>
        <div
          style={{
            width: 30,
            height: 30,
            borderRadius: '50%',
            background: c.navy,
            color: '#fff',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 12.5,
            fontWeight: 700,
          }}
        >
          AB
        </div>
      </div>
    </header>
  );
}

/* ---------------------------------------------------------------
   List view
------------------------------------------------------------------*/
function fmtDuration(min: number) {
  const s = Math.round(min * 60);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}m ${r}s`;
}
function fmtDurationSec(sec: number) {
  const m = Math.floor(sec / 60);
  const r = sec % 60;
  return m > 0 ? `${m}m ${r}s` : `${r}s`;
}

type StatusFilter = 'all' | RunStatus;

function RunListView({ runs, onOpen }: { runs: IngestRun[]; onOpen: (id: string) => void }) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<StatusFilter>('all');

  const totals = useMemo(() => {
    const totalRuns = runs.length;
    const totalPdfs = runs.reduce((a, r) => a + r.pdfsProcessed, 0);
    const totalCommitted = runs.reduce((a, r) => a + r.rowsCommitted, 0);
    const fallbackRuns = runs.filter((r) => r.llmFallback).length;
    return { totalRuns, totalPdfs, totalCommitted, fallbackRuns };
  }, [runs]);

  const filtered = useMemo(() => {
    return runs.filter((r) => {
      const matchesStatus = filter === 'all' || r.status === filter;
      const matchesQuery =
        query.trim() === '' ||
        r.date.toLowerCase().includes(query.toLowerCase()) ||
        r.pdfs.some((p) => p.filename.toLowerCase().includes(query.toLowerCase()));
      return matchesStatus && matchesQuery;
    });
  }, [runs, query, filter]);

  return (
    <div style={{ maxWidth: 1180, margin: '0 auto', padding: '28px 32px 64px' }}>
      <div style={{ marginBottom: 22 }}>
        <div style={{ fontSize: 13, color: c.muted, marginBottom: 4 }}>Admin</div>
        <h1 style={{ fontSize: 26, fontWeight: 700, color: c.ink, margin: 0, ...sans }}>
          Ingest run history
        </h1>
        <p style={{ fontSize: 14.5, color: c.body, marginTop: 6, maxWidth: 640 }}>
          Every pass of the CDSCO alert ingest pipeline — what came in, what got committed to the
          registry, and what needs a second look.
        </p>
      </div>

      <div style={{ display: 'flex', gap: 12, marginBottom: 24, flexWrap: 'wrap' }}>
        <StatCard label="Runs on record" value={String(totals.totalRuns)} />
        <StatCard label="PDFs processed" value={String(totals.totalPdfs)} />
        <StatCard label="Rows committed" value={totals.totalCommitted.toLocaleString('en-IN')} />
        <StatCard
          label="Runs using LLM fallback"
          value={`${totals.fallbackRuns}/${totals.totalRuns}`}
          sub="Low-confidence OCR routed to fallback"
        />
      </div>

      <div
        style={{
          display: 'flex',
          gap: 10,
          alignItems: 'center',
          marginBottom: 14,
          flexWrap: 'wrap',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            border: `1px solid ${c.border}`,
            borderRadius: 8,
            padding: '8px 12px',
            background: c.panel,
            flex: '1 1 260px',
            minWidth: 220,
          }}
        >
          <Search size={15} color={c.faint} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by date or PDF filename"
            style={{
              border: 'none',
              outline: 'none',
              fontSize: 13.5,
              width: '100%',
              color: c.ink,
              background: 'transparent',
            }}
          />
        </div>

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {(
            [
              ['all', 'All'],
              ['completed', 'Completed'],
              ['completed_with_errors', 'With errors'],
              ['failed', 'Failed'],
            ] as [StatusFilter, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setFilter(key)}
              style={{
                padding: '7px 13px',
                borderRadius: 999,
                fontSize: 13,
                fontWeight: 600,
                border: `1px solid ${filter === key ? c.navy : c.border}`,
                background: filter === key ? c.navy : c.panel,
                color: filter === key ? '#fff' : c.body,
                cursor: 'pointer',
              }}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div
        style={{
          background: c.panel,
          border: `1px solid ${c.border}`,
          borderRadius: 12,
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '128px 1fr 100px 210px 100px 110px 32px',
            padding: '11px 18px',
            fontSize: 12,
            fontWeight: 600,
            color: c.muted,
            textTransform: 'uppercase',
            letterSpacing: 0.3,
            background: c.bg,
            borderBottom: `1px solid ${c.border}`,
          }}
        >
          <div>Date</div>
          <div>Status</div>
          <div>PDFs</div>
          <div>Rows (committed / queued / rejected)</div>
          <div>Fallback</div>
          <div>Duration</div>
          <div />
        </div>

        {filtered.length === 0 && (
          <div style={{ padding: '40px 18px', textAlign: 'center', color: c.muted, fontSize: 14 }}>
            No runs match that filter.
          </div>
        )}

        {filtered.map((r, i) => (
          <button
            key={r.id}
            onClick={() => onOpen(r.id)}
            style={{
              display: 'grid',
              gridTemplateColumns: '128px 1fr 100px 210px 100px 110px 32px',
              width: '100%',
              textAlign: 'left',
              padding: '14px 18px',
              alignItems: 'center',
              background: 'transparent',
              border: 'none',
              borderBottom: i === filtered.length - 1 ? 'none' : `1px solid ${c.borderSoft}`,
              cursor: 'pointer',
              fontSize: 13.5,
            }}
            onMouseEnter={(e) => (e.currentTarget.style.background = c.bg)}
            onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
          >
            <div>
              <div style={{ fontWeight: 600, color: c.ink }}>{r.date}</div>
              <div style={{ fontSize: 12, color: c.faint, ...mono }}>{r.time}</div>
            </div>
            <div>
              <RunStatusBadge status={r.status} />
            </div>
            <div style={{ ...mono, color: c.ink }}>{r.pdfsProcessed}</div>
            <div style={{ ...mono, color: c.body, fontSize: 13 }}>
              <span style={{ color: c.success, fontWeight: 600 }}>{r.rowsCommitted}</span>
              {'  /  '}
              <span style={{ color: c.warning, fontWeight: 600 }}>{r.rowsQueued}</span>
              {'  /  '}
              <span style={{ color: c.danger, fontWeight: 600 }}>{r.rowsRejected}</span>
            </div>
            <div>
              <FallbackTag on={r.llmFallback} />
            </div>
            <div style={{ ...mono, color: c.body }}>{fmtDuration(r.durationMin)}</div>
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <ChevronRight size={16} color={c.faint} />
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------
   Detail view
------------------------------------------------------------------*/
function RunDetailView({
  run,
  onBack,
  onRerun,
}: {
  run: IngestRun;
  onBack: () => void;
  onRerun: (pdfId: string) => void;
}) {
  const [expanded, setExpanded] = useState<string | null>(
    run.pdfs.find((p) => p.errors.length > 0)?.id ?? null,
  );

  const errorCount = run.pdfs.reduce((a, p) => a + p.errors.length, 0);

  return (
    <div style={{ maxWidth: 1180, margin: '0 auto', padding: '28px 32px 64px' }}>
      <button
        onClick={onBack}
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 4,
          border: 'none',
          background: 'transparent',
          color: c.accent,
          fontSize: 13.5,
          fontWeight: 600,
          cursor: 'pointer',
          padding: 0,
          marginBottom: 18,
        }}
      >
        <ChevronLeft size={16} /> All runs
      </button>

      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          flexWrap: 'wrap',
          gap: 16,
          marginBottom: 22,
        }}
      >
        <div>
          <div style={{ fontSize: 13, color: c.muted, marginBottom: 4 }}>
            Run <span style={mono}>{run.id}</span>
          </div>
          <h1 style={{ fontSize: 24, fontWeight: 700, color: c.ink, margin: 0 }}>
            {run.date} · {run.time}
          </h1>
          <div style={{ fontSize: 13.5, color: c.body, marginTop: 6 }}>
            Triggered by {run.triggeredBy}
          </div>
        </div>
        <RunStatusBadge status={run.status} />
      </div>

      <div style={{ display: 'flex', gap: 12, marginBottom: 26, flexWrap: 'wrap' }}>
        <StatCard label="PDFs in this run" value={String(run.pdfsProcessed)} />
        <StatCard label="Rows committed" value={String(run.rowsCommitted)} />
        <StatCard label="Rows queued for review" value={String(run.rowsQueued)} />
        <StatCard label="Rows rejected" value={String(run.rowsRejected)} />
        <StatCard label="Duration" value={fmtDuration(run.durationMin)} />
      </div>

      <h2 style={{ fontSize: 15, fontWeight: 700, color: c.ink, marginBottom: 10 }}>
        Per-PDF breakdown
      </h2>

      <div
        style={{
          background: c.panel,
          border: `1px solid ${c.border}`,
          borderRadius: 12,
          overflow: 'hidden',
          marginBottom: 30,
        }}
      >
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1.6fr 1fr 110px 200px 110px 90px 130px',
            padding: '11px 18px',
            fontSize: 12,
            fontWeight: 600,
            color: c.muted,
            textTransform: 'uppercase',
            letterSpacing: 0.3,
            background: c.bg,
            borderBottom: `1px solid ${c.border}`,
          }}
        >
          <div>PDF</div>
          <div>Source alert</div>
          <div>Status</div>
          <div>Rows (ok / queued / rejected)</div>
          <div>Fallback</div>
          <div>Duration</div>
          <div />
        </div>

        {run.pdfs.map((p, i) => (
          <div
            key={p.id}
            style={{
              borderBottom: i === run.pdfs.length - 1 ? 'none' : `1px solid ${c.borderSoft}`,
            }}
          >
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '1.6fr 1fr 110px 200px 110px 90px 130px',
                padding: '13px 18px',
                alignItems: 'center',
                fontSize: 13.5,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                {p.errors.length > 0 ? (
                  <button
                    onClick={() => setExpanded(expanded === p.id ? null : p.id)}
                    style={{
                      border: 'none',
                      background: 'transparent',
                      cursor: 'pointer',
                      padding: 0,
                      display: 'flex',
                    }}
                    aria-label="Toggle error log"
                  >
                    <ChevronDown
                      size={15}
                      color={c.faint}
                      style={{
                        transform: expanded === p.id ? 'rotate(0deg)' : 'rotate(-90deg)',
                        transition: 'transform 120ms ease',
                      }}
                    />
                  </button>
                ) : (
                  <span style={{ width: 15 }} />
                )}
                <span
                  style={{
                    ...mono,
                    fontSize: 12.5,
                    color: c.ink,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  title={p.filename}
                >
                  {p.filename}
                </span>
              </div>
              <div
                style={{
                  color: c.body,
                  fontSize: 12.5,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
                title={p.sourceAlert}
              >
                {p.sourceAlert}
              </div>
              <div>
                <PdfStatusBadge status={p.status} />
              </div>
              <div style={{ ...mono, fontSize: 13 }}>
                <span style={{ color: c.success, fontWeight: 600 }}>{p.rowsCommitted}</span>
                {'  /  '}
                <span style={{ color: c.warning, fontWeight: 600 }}>{p.rowsQueued}</span>
                {'  /  '}
                <span style={{ color: c.danger, fontWeight: 600 }}>{p.rowsRejected}</span>
              </div>
              <div>
                <FallbackTag on={p.llmFallback} />
              </div>
              <div style={{ ...mono, color: c.body, fontSize: 12.5 }}>
                {fmtDurationSec(p.durationSec)}
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                {p.status === 'failed' && (
                  <button
                    onClick={() => onRerun(p.id)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '6px 12px',
                      borderRadius: 7,
                      fontSize: 12.5,
                      fontWeight: 600,
                      border: `1px solid ${c.navy}`,
                      background: c.navy,
                      color: '#fff',
                      cursor: 'pointer',
                    }}
                  >
                    <RotateCw size={12.5} />
                    Re-run
                  </button>
                )}
                {p.status === 're_running' && (
                  <span
                    style={{
                      fontSize: 12.5,
                      color: c.accent,
                      fontWeight: 600,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                    }}
                  >
                    <RotateCw size={12.5} style={{ animation: 'spin 1s linear infinite' }} />
                    Re-running
                  </span>
                )}
              </div>
            </div>

            {expanded === p.id && p.errors.length > 0 && (
              <div
                style={{
                  background: c.bg,
                  borderTop: `1px solid ${c.borderSoft}`,
                  padding: '12px 18px 16px 41px',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    fontSize: 12,
                    fontWeight: 700,
                    color: c.muted,
                    textTransform: 'uppercase',
                    letterSpacing: 0.3,
                    marginBottom: 8,
                  }}
                >
                  <FileWarning size={13} />
                  Error log · {p.errors.length} {p.errors.length === 1 ? 'entry' : 'entries'}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {p.errors.map((e, idx) => (
                    <div
                      key={idx}
                      style={{
                        display: 'flex',
                        gap: 12,
                        background: c.panel,
                        border: `1px solid ${e.severity === 'error' ? c.dangerBorder : c.warningBorder}`,
                        borderRadius: 8,
                        padding: '9px 12px',
                        fontSize: 12.5,
                      }}
                    >
                      <span style={{ ...mono, color: c.faint, flexShrink: 0 }}>{e.time}</span>
                      <span
                        style={{
                          flexShrink: 0,
                          fontWeight: 600,
                          color: e.severity === 'error' ? c.danger : c.warning,
                        }}
                      >
                        {e.scope}
                      </span>
                      <span style={{ color: c.body }}>{e.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>

      {errorCount > 0 && (
        <div style={{ fontSize: 12.5, color: c.muted }}>
          {errorCount} total log {errorCount === 1 ? 'entry' : 'entries'} across this run.
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------
   Root
------------------------------------------------------------------*/
export default function IngestRunHistoryPage() {
  const [runs, setRuns] = useState<IngestRun[]>(seedRuns);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const selectedRun = runs.find((r) => r.id === selectedId) ?? null;

  function handleRerun(pdfId: string) {
    if (!selectedId) return;
    setRuns((prev) =>
      prev.map((r) => {
        if (r.id !== selectedId) return r;
        return {
          ...r,
          pdfs: r.pdfs.map((p) => (p.id === pdfId ? { ...p, status: 're_running' } : p)),
        };
      }),
    );

    // simulate the re-run pipeline call
    setTimeout(() => {
      setRuns((prev) =>
        prev.map((r) => {
          if (r.id !== selectedId) return r;
          return {
            ...r,
            status: r.status === 'failed' ? 'completed_with_errors' : r.status,
            pdfs: r.pdfs.map((p) =>
              p.id === pdfId
                ? {
                    ...p,
                    status: 'committed',
                    rowsCommitted: p.rowsCommitted || 96,
                    rowsRejected: 0,
                    errors: [],
                  }
                : p,
            ),
          };
        }),
      );
    }, 2200);
  }

  return (
    <div style={{ minHeight: '100%', background: c.bg, ...sans }}>
      <style>{`
        @keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
        button:focus-visible, input:focus-visible { outline: 2px solid ${c.accent}; outline-offset: 2px; }
      `}</style>
      <Header />
      {selectedRun ? (
        <RunDetailView run={selectedRun} onBack={() => setSelectedId(null)} onRerun={handleRerun} />
      ) : (
        <RunListView runs={runs} onOpen={setSelectedId} />
      )}
    </div>
  );
}
