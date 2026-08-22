// pages/admin/Registry/index.tsx
// P19 — /admin/registry — Registry Management
// See docs/AushadhCheck_Work_Breakdown.md §8 for full spec.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';

interface RegistryRecord {
  id: string;
  batchNumber: string;
  drugName: string;
  manufacturer: string;
  nsqReason: string;
  publishedDate: string;
  extractionMethod: 'deterministic' | 'llm_fallback' | 'manual';
  deleted: boolean;
}

const MOCK_RECORDS: RegistryRecord[] = [
  {
    id: 'b1',
    batchNumber: 'AM00478',
    drugName: 'Amoxicillin 500mg',
    manufacturer: 'Sunrise Pharma Pvt Ltd',
    nsqReason: 'Failed dissolution test',
    publishedDate: '2026-05-10',
    extractionMethod: 'deterministic',
    deleted: false,
  },
  {
    id: 'b2',
    batchNumber: 'CFX2201',
    drugName: 'Cefixime 200mg',
    manufacturer: 'Vantage Labs',
    nsqReason: 'Assay out of specification',
    publishedDate: '2026-05-10',
    extractionMethod: 'llm_fallback',
    deleted: false,
  },
  {
    id: 'b3',
    batchNumber: 'IBU5678',
    drugName: 'Ibuprofen 400mg',
    manufacturer: 'Kiran Formulations',
    nsqReason: 'Label claim mismatch',
    publishedDate: '2026-04-22',
    extractionMethod: 'manual',
    deleted: false,
  },
];

export default function Registry() {
  const [records, setRecords] = useState<RegistryRecord[]>(MOCK_RECORDS);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [showCreate, setShowCreate] = useState(false);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return records.filter((r) => {
      if (r.deleted) return false;
      if (!q) return true;
      return (
        r.batchNumber.toLowerCase().includes(q) ||
        r.drugName.toLowerCase().includes(q) ||
        r.manufacturer.toLowerCase().includes(q)
      );
    });
  }, [records, query]);

  function toggleSelected(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function softDelete(id: string) {
    // TODO(api-integration): adminApi.softDeleteRecord(id). Spec requires
    // soft delete "with audit trail" (§8) — server writes the audit
    // record per §3.11, this only marks the row hidden client-side.
    setRecords((prev) => prev.map((r) => (r.id === id ? { ...r, deleted: true } : r)));
  }

  function bulkExport() {
    // TODO(api-integration): call the real export endpoint once it exists
    // and stream the response, rather than exporting only what's loaded
    // client-side.
    const rows = records.filter((r) => selected.has(r.id));
    const header = 'batch_number,drug_name,manufacturer,nsq_reason,published_date\n';
    const body = rows
      .map((r) =>
        [r.batchNumber, r.drugName, r.manufacturer, r.nsqReason, r.publishedDate].join(','),
      )
      .join('\n');
    const blob = new Blob([header + body], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'registry-export.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P19</p>
      <h1 className="mt-1 text-xl font-semibold text-brand-900">Registry management</h1>
      <p className="mt-2 text-sm text-slate-600">
        Search and edit registry records. Manually add alerts published outside the standard PDF
        format.
      </p>

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search batch, drug, or manufacturer"
          className="min-w-64 flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700"
        />
        <button
          type="button"
          onClick={() => setShowCreate(true)}
          className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800"
        >
          Add record manually
        </button>
        <button
          type="button"
          onClick={bulkExport}
          disabled={selected.size === 0}
          className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Export selected ({selected.size})
        </button>
      </div>

      {/* TODO(api-integration): loading skeleton + error state go here,
          before the empty-state check, once this reads from useQuery. */}
      <div className="mt-4 overflow-hidden rounded-xl border border-slate-200 bg-white">
        {visible.length === 0 ? (
          <div className="px-4 py-10 text-center text-sm text-slate-400">No matching records.</div>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-100 bg-slate-50 text-xs text-slate-500">
              <tr>
                <th className="w-8 px-4 py-3" />
                <th className="px-4 py-3 font-medium">Batch</th>
                <th className="px-4 py-3 font-medium">Drug</th>
                <th className="px-4 py-3 font-medium">Manufacturer</th>
                <th className="px-4 py-3 font-medium">Reason</th>
                <th className="px-4 py-3 font-medium">Published</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visible.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3">
                    <input
                      type="checkbox"
                      checked={selected.has(r.id)}
                      onChange={() => toggleSelected(r.id)}
                      aria-label={`Select ${r.batchNumber}`}
                    />
                  </td>
                  <td className="px-4 py-3">
                    <Link
                      to={`/batch/${r.id}`}
                      className="text-info underline underline-offset-2 hover:no-underline"
                    >
                      {r.batchNumber}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{r.drugName}</td>
                  <td className="px-4 py-3 text-slate-600">{r.manufacturer}</td>
                  <td className="px-4 py-3 text-slate-600">{r.nsqReason}</td>
                  <td className="px-4 py-3 text-slate-600">{r.publishedDate}</td>
                  <td className="px-4 py-3">
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                      {r.extractionMethod}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <button
                      type="button"
                      onClick={() => softDelete(r.id)}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* ASSUMPTION: "manual record creation" (spec) needs its own form —
          stubbed as a placeholder panel below since the full field set
          (mfg/exp date, label claim, testing lab, source PDF for
          non-standard alerts) isn't specified in §8 beyond field names
          already used elsewhere (BatchDetail). Build out fully once
          confirmed, and make sure I3/I7 apply: does a manually-created
          record skip the review queue, or still require one? Not stated —
          ask before shipping this for real. */}
      {showCreate && (
        <div className="mt-6 rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-800">Add record manually</h2>
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="text-sm text-slate-500 hover:text-slate-700"
            >
              Close
            </button>
          </div>
          <p className="mt-2 text-sm text-slate-500">
            Form not yet built — needs confirmation on whether manually-created records bypass the
            review queue (I3) before implementing submit.
          </p>
        </div>
      )}
    </div>
  );
}
