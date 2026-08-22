// P17 — /admin/review
// Placeholder. See docs/AushadhCheck_Work_Breakdown.md §8 for the full spec.
// export default function ReviewQueue() {
//   return (
//     <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
//       <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P17</p>
//       <h1 className="mt-1 text-xl font-semibold text-brand-900">ReviewQueue</h1>
//       <p className="mt-2 text-sm text-slate-600">Not implemented yet.</p>
//     </div>
//   );
// }
// @ts-nocheck
import React,{ useState, useEffect, useRef } from "react";
import { Search, Keyboard, Check, X, ChevronRight, RotateCcw } from "lucide-react";

const REASON_META = {
  low_confidence: { label: "Low OCR confidence", color: "amber" },
  ambiguous_batch: { label: "Ambiguous batch format", color: "rose" },
  split_row: { label: "Row split across pages", color: "orange" },
  missing_field: { label: "Missing field", color: "sky" },
  duplicate_candidate: { label: "Possible duplicate", color: "violet" },
};

const METHOD_META = {
  deterministic: { label: "Deterministic", color: "teal" },
  llm_fallback: { label: "LLM fallback", color: "amber" },
};

const REJECT_REASONS = [
  "Not a genuine NSQ / recall entry",
  "Batch number unreadable",
  "Duplicate of existing record",
  "Needs manual re-scan",
];

const INITIAL_ITEMS = [
  {
    id: "PQ-1042",
    ingestRun: "CDSCO-2026-08-R14",
    sourcePdf: "NSQ_Alert_Aug2026.pdf",
    page: 3,
    failureReason: "low_confidence",
    extraction: "llm_fallback",
    confidence: 0.62,
    status: "pending",
    draft: {
      drugName: "Ciprofloxacin Tablets IP 500mg",
      batchNo: "CFX/22B/O091",
      manufacturer: "Zenex Pharma Ltd., Baddi, HP",
      alertType: "NSQ – Assay failure",
      authority: "CDL Kolkata",
      month: "Aug 2026",
    },
    raw: [
      "3.  Drg Name: Ciprofloxacin Tab IP 500mg",
      "    Batch No: CFX/22B/O091  (mfd 04/2025)",
      "    Mfr: Zenex Pharma Ltd., Baddi, HP",
      "    Reason: Assay 87.2% (fails IP limit 90-110%)",
      "    State Lab: CDL Kolkata   Ref: KOL/2026/0442",
    ],
  },
  {
    id: "PQ-1043",
    ingestRun: "CDSCO-2026-08-R14",
    sourcePdf: "NSQ_Alert_Aug2026.pdf",
    page: 4,
    failureReason: "ambiguous_batch",
    extraction: "llm_fallback",
    confidence: 0.54,
    status: "pending",
    draft: {
      drugName: "Paracetamol Tablets IP 500mg",
      batchNo: "PCT-O5I-2O25",
      manufacturer: "Blue Cross Labs Pvt Ltd",
      alertType: "NSQ – Disintegration failure",
      authority: "RDTL Chandigarh",
      month: "Aug 2026",
    },
    raw: [
      "4.  Drug Name : Paracetamol Tab IP 5OOmg",
      "    B.No : PCT-O5I-2O25   Mfg: O3/2O25",
      "    Manufactured by : Blue Cross Labs Pvt Ltd",
      "    Reason for NSQ : Disintegration time exceeds limit",
      "    (scan note: 0/O and 1/I ambiguity in batch code)",
    ],
  },
  {
    id: "PQ-1044",
    ingestRun: "CDSCO-2026-08-R14",
    sourcePdf: "NSQ_Alert_Aug2026.pdf",
    page: 6,
    failureReason: "split_row",
    extraction: "deterministic",
    confidence: null,
    status: "pending",
    draft: {
      drugName: "Metformin Hydrochloride Tablets IP 500mg",
      batchNo: "MET/1187/25",
      manufacturer: "Sunrise Remedies Pvt Ltd",
      alertType: "NSQ – Dissolution failure",
      authority: "CDL Guwahati",
      month: "Aug 2026",
    },
    raw: [
      "6. Metformin Hydrochloride Tablets IP 500mg",
      "   Batch: MET/1187/25",
      "   ................ [row continues next page] ................",
      "   --- page break ---",
      "   Mfr: Sunrise Remedies Pvt Ltd, Ahmedabad",
      "   Reason: Dissolution Q value 62% (limit 80% in 45 min)",
    ],
  },
  {
    id: "PQ-1045",
    ingestRun: "CDSCO-2026-07-R09",
    sourcePdf: "Recall_Notice_Jul2026.pdf",
    page: 1,
    failureReason: "missing_field",
    extraction: "deterministic",
    confidence: null,
    status: "pending",
    draft: {
      drugName: "Amoxicillin & Clavulanic Acid Tablets 625mg",
      batchNo: "AMX/CLV/0231",
      manufacturer: "",
      alertType: "Voluntary recall",
      authority: "State Drug Controller, Maharashtra",
      month: "Jul 2026",
    },
    raw: [
      "1. Product: Amoxicillin & Clavulanic Acid Tablets 625mg",
      "   Batch No: AMX/CLV/0231",
      "   Manufacturer: [field not printed on notice]",
      "   Reason: Stability failure at 24-month timepoint",
      "   Issued by: State Drug Controller, Maharashtra",
    ],
  },
  {
    id: "PQ-1046",
    ingestRun: "CDSCO-2026-07-R09",
    sourcePdf: "Recall_Notice_Jul2026.pdf",
    page: 2,
    failureReason: "duplicate_candidate",
    extraction: "llm_fallback",
    confidence: 0.71,
    status: "pending",
    draft: {
      drugName: "Amoxicillin & Clavulanic Acid Tablets 625mg",
      batchNo: "AMX/CLV/0231",
      manufacturer: "Cardinal Pharma Works",
      alertType: "Voluntary recall",
      authority: "State Drug Controller, Maharashtra",
      month: "Jul 2026",
    },
    raw: [
      "2. (duplicate listing in notice appendix)",
      "   Product: Amoxicillin & Clavulanic Acid Tablets 625mg",
      "   Batch No: AMX/CLV/0231   Mfr: Cardinal Pharma Works",
      "   Note: appears identical to entry #1, page 1",
    ],
  },
  {
    id: "PQ-1047",
    ingestRun: "CDSCO-2026-08-R15",
    sourcePdf: "NSQ_Alert_Aug2026_Addendum.pdf",
    page: 1,
    failureReason: "low_confidence",
    extraction: "llm_fallback",
    confidence: 0.58,
    status: "pending",
    draft: {
      drugName: "Ofloxacin & Ornidazole Tablets",
      batchNo: "OFN/ORN/44B",
      manufacturer: "Vitalife Pharma",
      alertType: "NSQ – Related substances",
      authority: "CDL Mumbai",
      month: "Aug 2026",
    },
    raw: [
      "1. Ofloxacin & Orn1dazole Tablets",
      "   Batch : OFN/ORN/44B",
      "   Mfr : Vita1ife Pharma",
      "   Reason : Related substances 2.1% (limit 1.0%)",
    ],
  },
  {
    id: "PQ-1048",
    ingestRun: "CDSCO-2026-08-R15",
    sourcePdf: "NSQ_Alert_Aug2026_Addendum.pdf",
    page: 2,
    failureReason: "ambiguous_batch",
    extraction: "deterministic",
    confidence: null,
    status: "approved",
    draft: {
      drugName: "Diclofenac Sodium Injection",
      batchNo: "DFS-091-25",
      manufacturer: "Kaveri Formulations",
      alertType: "NSQ – Sterility failure",
      authority: "CDL Chennai",
      month: "Aug 2026",
    },
    raw: [
      "2. Diclofenac Sodium Injection",
      "   Batch DFS-091-25",
      "   Mfr Kaveri Formulations",
      "   Reason: Sterility test failure",
    ],
  },
  {
    id: "PQ-1049",
    ingestRun: "CDSCO-2026-06-R05",
    sourcePdf: "NSQ_Alert_Jun2026.pdf",
    page: 8,
    failureReason: "split_row",
    extraction: "llm_fallback",
    confidence: 0.66,
    status: "rejected",
    rejectReason: "Batch number unreadable",
    draft: {
      drugName: "Azithromycin Tablets IP 500mg",
      batchNo: "???-2025",
      manufacturer: "Trident Life Sciences",
      alertType: "NSQ – Assay failure",
      authority: "CDL Hyderabad",
      month: "Jun 2026",
    },
    raw: [
      "8. Azithromycin Tab...",
      "   [scan artefact obscures batch code]",
      "   Mfr: Trident Life Sciences",
    ],
  },
  {
    id: "PQ-1050",
    ingestRun: "CDSCO-2026-06-R05",
    sourcePdf: "NSQ_Alert_Jun2026.pdf",
    page: 9,
    failureReason: "missing_field",
    extraction: "deterministic",
    confidence: null,
    status: "approved",
    draft: {
      drugName: "Ranitidine Tablets IP 150mg",
      batchNo: "RAN/150/0912",
      manufacturer: "Highgrade Pharma",
      alertType: "NSQ – Label claim",
      authority: "CDL Kolkata",
      month: "Jun 2026",
    },
    raw: [
      "9. Ranitidine Tablets IP 150mg",
      "   Batch: RAN/150/0912",
      "   Mfr: Highgrade Pharma",
      "   Reason: Label claim mismatch",
    ],
  },
  {
    id: "PQ-1051",
    ingestRun: "CDSCO-2026-08-R14",
    sourcePdf: "NSQ_Alert_Aug2026.pdf",
    page: 11,
    failureReason: "duplicate_candidate",
    extraction: "deterministic",
    confidence: null,
    status: "pending",
    draft: {
      drugName: "Pantoprazole Gastro-resistant Tablets 40mg",
      batchNo: "PNT/GR/771",
      manufacturer: "Cosme Remedies Ltd",
      alertType: "NSQ – Dissolution failure",
      authority: "CDL Kolkata",
      month: "Aug 2026",
    },
    raw: [
      "11. Pantoprazole Gastro-resistant Tablets 40mg",
      "    Batch: PNT/GR/771",
      "    Mfr: Cosme Remedies Ltd",
      "    Reason: Dissolution 58% at 60 min (limit 75%)",
      "    Cross-check: similar entry filed under run R13 — verify not duplicate",
    ],
  },
];

const SHORTCUTS = [
  { keys: "↓ / j", desc: "Next record in queue" },
  { keys: "↑ / k", desc: "Previous record in queue" },
  { keys: "A", desc: "Approve current record" },
  { keys: "R", desc: "Reject current record" },
  { keys: "E", desc: "Jump to drug-name field" },
  { keys: "⌘ / Ctrl + Enter", desc: "Save edits & approve" },
  { keys: "X", desc: "Toggle bulk-select on current record" },
  { keys: "Shift + A", desc: "Approve all selected records" },
  { keys: "Esc", desc: "Clear selection / close panel" },
  { keys: "?", desc: "Toggle this panel" },
];

/* -------------------------------- helpers -------------------------------- */

function Badge({ label, color }) {
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full border whitespace-nowrap bg-${color}-50 text-${color}-700 border-${color}-200`}
    >
      {label}
    </span>
  );
}

function Field({ label, value, onChange, mono, inputRef, as = "input", options }) {
  const baseClass =
    "w-full border border-slate-300 rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:border-transparent " +
    (mono ? "font-mono" : "");
  return (
    <label className="block mb-3">
      <span className="block text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1">
        {label}
      </span>
      {as === "select" ? (
        <select
          ref={inputRef}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={baseClass}
          style={{ "--tw-ring-color": "var(--ink)" }}
        >
          {options.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      ) : (
        <input
          ref={inputRef}
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={baseClass}
          style={{ "--tw-ring-color": "var(--ink)" }}
        />
      )}
    </label>
  );
}

function draftsEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/* -------------------------------- component ------------------------------- */

export default function ParseReviewQueue() {
  const [items, setItems] = useState(INITIAL_ITEMS);
  const [statusTab, setStatusTab] = useState("pending");
  const [filterRun, setFilterRun] = useState("all");
  const [filterReason, setFilterReason] = useState("all");
  const [filterPdf, setFilterPdf] = useState("all");
  const [search, setSearch] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [drafts, setDrafts] = useState({});
  const [rejectPickerOpen, setRejectPickerOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [toast, setToast] = useState(null);
  const nameInputRef = useRef(null);

  const ingestRuns = [...new Set(items.map((i) => i.ingestRun))];
  const sourcePdfs = [...new Set(items.map((i) => i.sourcePdf))];
  const alertTypeOptions = [...new Set(items.map((i) => i.draft.alertType))];

  const filteredItems = items.filter((it) => {
    if (statusTab !== "all" && it.status !== statusTab) return false;
    if (filterRun !== "all" && it.ingestRun !== filterRun) return false;
    if (filterReason !== "all" && it.failureReason !== filterReason) return false;
    if (filterPdf !== "all" && it.sourcePdf !== filterPdf) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const hay = `${it.draft.drugName} ${it.draft.batchNo} ${it.draft.manufacturer}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  useEffect(() => {
    if (activeIndex > filteredItems.length - 1) {
      setActiveIndex(Math.max(0, filteredItems.length - 1));
    }
  }, [filteredItems.length, activeIndex]);

  const active = filteredItems[activeIndex] || null;

  function getDraft(item) {
    return drafts[item.id] ?? item.draft;
  }
  function updateField(id, key, value) {
    setDrafts((prev) => ({
      ...prev,
      [id]: { ...(prev[id] ?? items.find((i) => i.id === id).draft), [key]: value },
    }));
  }
  function isDirty(item) {
    return !draftsEqual(getDraft(item), item.draft);
  }

  function approveItem(id, draft, dirty) {
    setItems((prev) =>
      prev.map((it) =>
        it.id === id ? { ...it, status: "approved", draft, resolvedVia: dirty ? "edited" : "approved" } : it
      )
    );
  }
  function rejectItem(id, reason) {
    setItems((prev) => (prev.map((it) => (it.id === id ? { ...it, status: "rejected", rejectReason: reason } : it))));
  }
  function reopenItem(id) {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, status: "pending", rejectReason: undefined } : it)));
  }

  function handleApprove() {
    if (!active || active.status !== "pending") return;
    const draft = getDraft(active);
    const dirty = isDirty(active);
    approveItem(active.id, draft, dirty);
    setToast({ msg: dirty ? "Saved edits & approved" : "Approved", tone: "good" });
  }
  function confirmReject(reason) {
    if (!active) return;
    rejectItem(active.id, reason);
    setRejectPickerOpen(false);
    setToast({ msg: `Rejected — ${reason}`, tone: "bad" });
  }
  function toggleSelect(id) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }
  const pendingFilteredIds = filteredItems.filter((i) => i.status === "pending").map((i) => i.id);
  const allFilteredSelected =
    pendingFilteredIds.length > 0 && pendingFilteredIds.every((id) => selectedIds.has(id));
  function toggleSelectAllFiltered() {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allFilteredSelected) pendingFilteredIds.forEach((id) => next.delete(id));
      else pendingFilteredIds.forEach((id) => next.add(id));
      return next;
    });
  }
  function bulkApprove() {
    const idsToApprove = filteredItems
      .filter((it) => selectedIds.has(it.id) && it.status === "pending")
      .map((it) => it.id);
    if (idsToApprove.length === 0) return;
    setItems((prev) =>
      prev.map((it) =>
        idsToApprove.includes(it.id)
          ? { ...it, status: "approved", draft: drafts[it.id] ?? it.draft, resolvedVia: "bulk" }
          : it
      )
    );
    setSelectedIds(new Set());
    setToast({ msg: `Approved ${idsToApprove.length} record${idsToApprove.length > 1 ? "s" : ""}`, tone: "good" });
  }

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 2400);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    function onKeyDown(e) {
      const tag = (e.target.tagName || "").toLowerCase();
      const isTyping = tag === "input" || tag === "textarea" || tag === "select";

      if (shortcutsOpen) {
        if (e.key === "Escape" || e.key === "?") setShortcutsOpen(false);
        return;
      }
      if (rejectPickerOpen) {
        if (e.key === "Escape") {
          setRejectPickerOpen(false);
          return;
        }
        const idx = parseInt(e.key, 10);
        if (!isNaN(idx) && idx >= 1 && idx <= REJECT_REASONS.length) {
          e.preventDefault();
          confirmReject(REJECT_REASONS[idx - 1]);
        }
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        handleApprove();
        return;
      }
      if (isTyping) {
        if (e.key === "Escape") e.target.blur();
        return;
      }
      switch (e.key) {
        case "j":
        case "ArrowDown":
          e.preventDefault();
          setActiveIndex((i) => Math.min(i + 1, filteredItems.length - 1));
          break;
        case "k":
        case "ArrowUp":
          e.preventDefault();
          setActiveIndex((i) => Math.max(i - 1, 0));
          break;
        case "a":
          handleApprove();
          break;
        case "r":
          if (active && active.status === "pending") setRejectPickerOpen(true);
          break;
        case "e":
          nameInputRef.current?.focus();
          break;
        case "x":
          if (active) toggleSelect(active.id);
          break;
        case "A":
          if (e.shiftKey) bulkApprove();
          break;
        case "?":
          setShortcutsOpen(true);
          break;
        case "Escape":
          setSelectedIds(new Set());
          break;
        default:
          break;
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const pendingCount = items.filter((i) => i.status === "pending").length;
  const approvedCount = items.filter((i) => i.status === "approved").length;
  const rejectedCount = items.filter((i) => i.status === "rejected").length;

  const activeDraft = active ? getDraft(active) : null;
  const activeDirty = active ? isDirty(active) : false;

  return (
    <div
      style={{ "--ink": "#10233d", "--paper": "#faf9f6", fontFamily: '-apple-system, "Segoe UI", sans-serif' }}
      className="min-h-screen"
      >
      <style>{`
        .perf { background-image: radial-gradient(circle, #cbd2db 1.5px, transparent 1.6px); background-size: 100% 14px; background-position: center; }
        .stamp { border: 2px dashed #b7ab8e; }
        @keyframes slideIn { from { transform: translateY(8px); opacity:0 } to { transform: translateY(0); opacity:1 } }
        .toast-in { animation: slideIn .18s ease-out; }
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-thumb { background: #d7d2c4; border-radius: 8px; }
      `}</style>

      {/* header */}
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between sticky top-0 z-20 flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <span style={{ color: "var(--ink)" }} className="text-xl font-bold tracking-tight">
            AushadhCheck
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-sm text-slate-500">Admin</span>
          <ChevronRight size={14} className="text-slate-300" />
          <span className="text-sm font-medium" style={{ color: "var(--ink)" }}>
            Parse review queue
          </span>
        </div>
        <button
          onClick={() => setShortcutsOpen(true)}
          className="flex items-center gap-1.5 text-xs text-slate-500 border border-slate-200 rounded-full px-3 py-1.5 hover:bg-slate-50"
        >
          <Keyboard size={13} /> Shortcuts
          <kbd className="text-xs bg-slate-100 px-1.5 rounded">?</kbd>
        </button>
      </header>

      {/* stats strip */}
      <div style={{ backgroundColor: "var(--ink)" }} className="px-6 py-3 flex items-center gap-8 text-white flex-wrap">
        <StripStat value={pendingCount} label="Pending review" />
        <StripStat value={approvedCount} label="Approved" />
        <StripStat value={rejectedCount} label="Rejected" />
        <StripStat value={ingestRuns.length} label="Ingest runs" />
      </div>

      {/* filters */}
      <div className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap items-center gap-2">
        {["pending", "approved", "rejected", "all"].map((s) => (
          <button
            key={s}
            onClick={() => setStatusTab(s)}
            className={`text-xs font-medium px-3 py-1.5 rounded-full border ${
              statusTab === s ? "text-white" : "text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
            style={statusTab === s ? { backgroundColor: "var(--ink)", borderColor: "var(--ink)" } : {}}
          >
            {s[0].toUpperCase() + s.slice(1)}
          </button>
        ))}
        <span className="text-slate-200 mx-1">|</span>
        <select
          value={filterRun}
          onChange={(e) => setFilterRun(e.target.value)}
          className="text-xs border border-slate-300 rounded-md px-2 py-1.5 bg-white text-slate-600"
        >
          <option value="all">Ingest run: all</option>
          {ingestRuns.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
        <select
          value={filterReason}
          onChange={(e) => setFilterReason(e.target.value)}
          className="text-xs border border-slate-300 rounded-md px-2 py-1.5 bg-white text-slate-600"
        >
          <option value="all">Failure reason: all</option>
          {Object.entries(REASON_META).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </select>
        <select
          value={filterPdf}
          onChange={(e) => setFilterPdf(e.target.value)}
          className="text-xs border border-slate-300 rounded-md px-2 py-1.5 bg-white text-slate-600 max-w-xs"
        >
          <option value="all">Source PDF: all</option>
          {sourcePdfs.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <div className="relative ml-auto">
          <Search size={14} className="absolute left-2.5 top-2.5 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search drug, batch, manufacturer…"
            className="text-xs border border-slate-300 rounded-md pl-8 pr-3 py-2 w-64 bg-white"
          />
        </div>
      </div>

      {/* main */}
      <div className="flex flex-col lg:flex-row gap-4 p-4">
        {/* queue list */}
        <aside className="lg:w-80 w-full bg-white border border-slate-200 rounded-lg flex flex-col shrink-0">
          <div className="flex items-center gap-2 px-3 py-2 border-b border-slate-100 text-xs text-slate-500">
            <input
              type="checkbox"
              checked={allFilteredSelected}
              onChange={toggleSelectAllFiltered}
              disabled={pendingFilteredIds.length === 0}
            />
            <span>{filteredItems.length} in view</span>
            {selectedIds.size > 0 && (
              <div className="ml-auto flex items-center gap-2">
                <span className="font-medium" style={{ color: "var(--ink)" }}>
                  {selectedIds.size} selected
                </span>
                <button
                  onClick={bulkApprove}
                  className="flex items-center gap-1 text-white text-xs font-medium px-2 py-1 rounded-md"
                  style={{ backgroundColor: "var(--ink)" }}
                >
                  <Check size={12} /> Approve
                </button>
              </div>
            )}
          </div>

          <div className="max-h-[70vh] overflow-y-auto">
            {filteredItems.length === 0 && (
              <div className="p-6 text-sm text-slate-400 text-center">Nothing matches these filters.</div>
            )}
            {filteredItems.map((it, idx) => {
              const rm = REASON_META[it.failureReason];
              const mm = METHOD_META[it.extraction];
              const isActive = idx === activeIndex;
              return (
                <div
                  key={it.id}
                  onClick={() => setActiveIndex(idx)}
                  className={`flex items-start gap-2 px-3 py-2.5 border-b border-slate-100 cursor-pointer border-l-4 ${
                    isActive ? "bg-slate-50" : "hover:bg-slate-50 border-l-transparent"
                  }`}
                  style={isActive ? { borderLeftColor: "var(--ink)" } : {}}
                >
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={selectedIds.has(it.id)}
                    onClick={(e) => e.stopPropagation()}
                    onChange={() => toggleSelect(it.id)}
                  />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium text-slate-800 truncate">{it.draft.drugName}</div>
                    <div className="text-xs text-slate-500 font-mono truncate">
                      {it.draft.batchNo} · {it.sourcePdf}
                    </div>
                    <div className="flex gap-1.5 mt-1.5 flex-wrap">
                      <Badge label={rm.label} color={rm.color} />
                      <Badge
                        label={mm.label + (it.confidence ? ` · ${Math.round(it.confidence * 100)}%` : "")}
                        color={mm.color}
                      />
                      {it.status !== "pending" && (
                        <Badge
                          label={it.status[0].toUpperCase() + it.status.slice(1)}
                          color={it.status === "approved" ? "green" : "slate"}
                        />
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </aside>

        {/* detail */}
        <main className="flex-1 min-w-0">
          {!active ? (
            <div className="bg-white border border-slate-200 rounded-lg p-12 text-center text-slate-400">
              Queue clear for these filters.
            </div>
          ) : (
            <>
              <div className="bg-white border border-slate-200 rounded-lg px-5 py-3 mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-xs text-slate-400 font-mono">
                    {active.id} · {active.ingestRun} · {active.sourcePdf} · p.{active.page}
                  </div>
                  <div className="text-base font-semibold" style={{ color: "var(--ink)" }}>
                    {activeDraft.drugName}
                  </div>
                </div>

                {active.status === "pending" ? (
                  <div className="relative flex items-center gap-2">
                    <button
                      onClick={handleApprove}
                      className="flex items-center gap-1.5 text-white text-sm font-medium px-3 py-2 rounded-md"
                      style={{ backgroundColor: "var(--ink)" }}
                    >
                      <Check size={14} /> {activeDirty ? "Save & approve" : "Approve"}
                      <kbd className="text-xs bg-white/20 px-1 rounded">A</kbd>
                    </button>
                    <button
                      onClick={() => setRejectPickerOpen((v) => !v)}
                      className="flex items-center gap-1.5 text-sm font-medium px-3 py-2 rounded-md border border-rose-300 text-rose-700 hover:bg-rose-50"
                    >
                      <X size={14} /> Reject
                      <kbd className="text-xs bg-rose-100 px-1 rounded">R</kbd>
                    </button>

                    {rejectPickerOpen && (
                      <div className="absolute right-0 top-11 w-72 bg-white border border-slate-200 rounded-lg shadow-lg z-30 p-2">
                        <div className="text-xs text-slate-400 px-2 pb-1">Pick a reason (press 1–4)</div>
                        {REJECT_REASONS.map((r, i) => (
                          <button
                            key={r}
                            onClick={() => confirmReject(r)}
                            className="w-full text-left text-sm px-2 py-1.5 rounded-md hover:bg-rose-50 flex items-center gap-2"
                          >
                            <span className="text-xs text-slate-400 font-mono">{i + 1}</span>
                            {r}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center gap-3 text-sm">
                    <Badge
                      label={active.status === "approved" ? "Approved" : `Rejected — ${active.rejectReason}`}
                      color={active.status === "approved" ? "green" : "slate"}
                    />
                    <button
                      onClick={() => reopenItem(active.id)}
                      className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"
                    >
                      <RotateCcw size={12} /> Reopen
                    </button>
                  </div>
                )}
              </div>

              {/* split view */}
              <div className="grid grid-cols-1 md:grid-cols-2 bg-white border border-slate-200 rounded-lg overflow-hidden relative">
                <div className="hidden md:block absolute left-1/2 top-0 bottom-0 w-px perf" />

                <div className="p-5 border-b md:border-b-0 border-slate-100">
                  <div className="stamp inline-block px-2 py-0.5 -rotate-1 text-xs font-mono uppercase tracking-widest text-slate-500 mb-3">
                    Copy 1 · Raw extract
                  </div>
                  <div className="bg-slate-50 border border-slate-200 rounded-md overflow-hidden">
                    {active.raw.map((line, i) => (
                      <div key={i} className="flex text-xs font-mono">
                        <span className="w-8 shrink-0 text-right pr-2 py-1 text-slate-300 select-none border-r border-slate-200">
                          {i + 1}
                        </span>
                        <span className="px-3 py-1 text-slate-700 whitespace-pre-wrap">{line}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="p-5">
                  <div className="stamp inline-block px-2 py-0.5 rotate-1 text-xs font-mono uppercase tracking-widest text-slate-500 mb-3">
                    Copy 2 · Structured row
                  </div>
                  <Field
                    label="Drug name"
                    value={activeDraft.drugName}
                    onChange={(v) => updateField(active.id, "drugName", v)}
                    inputRef={nameInputRef}
                  />
                  <Field
                    label="Batch number"
                    value={activeDraft.batchNo}
                    mono
                    onChange={(v) => updateField(active.id, "batchNo", v)}
                  />
                  <Field
                    label="Manufacturer"
                    value={activeDraft.manufacturer}
                    onChange={(v) => updateField(active.id, "manufacturer", v)}
                  />
                  <Field
                    as="select"
                    label="Alert type"
                    value={activeDraft.alertType}
                    options={alertTypeOptions}
                    onChange={(v) => updateField(active.id, "alertType", v)}
                  />
                  <Field
                    label="Issuing authority"
                    value={activeDraft.authority}
                    onChange={(v) => updateField(active.id, "authority", v)}
                  />
                  <Field
                    label="Alert month"
                    value={activeDraft.month}
                    onChange={(v) => updateField(active.id, "month", v)}
                  />
                </div>
              </div>
            </>
          )}
        </main>
      </div>

      {/* shortcuts modal */}
      {shortcutsOpen && (
        <div
          className="fixed inset-0 bg-slate-900/40 flex items-center justify-center z-40"
          onClick={() => setShortcutsOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="bg-white rounded-lg shadow-xl w-full max-w-sm p-5"
          >
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold" style={{ color: "var(--ink)" }}>
                Keyboard shortcuts
              </h2>
              <button onClick={() => setShortcutsOpen(false)} className="text-slate-400 hover:text-slate-700">
                <X size={16} />
              </button>
            </div>
            <div className="space-y-2">
              {SHORTCUTS.map((s) => (
                <div key={s.desc} className="flex items-center justify-between text-sm">
                  <span className="text-slate-600">{s.desc}</span>
                  <kbd className="text-xs bg-slate-100 px-2 py-0.5 rounded font-mono text-slate-600">{s.keys}</kbd>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* toast */}
      {toast && (
        <div
          className={`toast-in fixed bottom-6 right-6 text-sm px-4 py-2.5 rounded-md shadow-lg text-white z-50 ${
            toast.tone === "bad" ? "bg-rose-700" : ""
          }`}
          style={toast.tone !== "bad" ? { backgroundColor: "var(--ink)" } : {}}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}

function StripStat({ value, label }) {
  return (
    <div>
      <div className="text-xl font-bold leading-none">{value}</div>
      <div className="text-xs text-white/60 mt-0.5">{label}</div>
    </div>
  );
}
