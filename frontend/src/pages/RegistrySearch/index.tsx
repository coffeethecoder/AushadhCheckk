// P11 — /registry
// Placeholder. See docs/AushadhCheck_Work_Breakdown.md §8 for the full spec.
// export default function RegistrySearch() {
//   return (
//     <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
//       <p className="text-xs font-medium uppercase tracking-wide text-slate-500">P11</p>
//       <h1 className="mt-1 text-xl font-semibold text-brand-900">RegistrySearch</h1>
//       <p className="mt-2 text-sm text-slate-600">Not implemented yet.</p>
//     </div>
//   );
// }
import React, { useState } from "react";
import {
  ScanBarcode,
  QrCode,
  Pill,
  Search,
  ShieldCheck,
  Database,
  Flag,
  Download,
  Copy,
  Calendar,
  Factory,
  Server,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Building2,
  Users,
  X,
} from "lucide-react";

const tabs = [
  { key: "batch", label: "Batch Number", icon: ScanBarcode },
  { key: "barcode", label: "Barcode / QR", icon: QrCode },
  { key: "name", label: "Medicine Name", icon: Pill },
];

const howItWorks = [
  {
    icon: ScanBarcode,
    title: "1. Enter Batch Details",
    desc: "Provide batch number, scan barcode/QR or search by medicine name.",
  },
  {
    icon: Database,
    title: "2. We Check",
    desc: "We verify the details with official CDSCO databases.",
  },
  {
    icon: ShieldCheck,
    title: "3. Get Results",
    desc: "Instantly see if the batch is safe or if there are any alerts.",
  },
];

const safetyTips = [
  { icon: ShieldCheck, text: "Always check batch number before use." },
  { icon: Building2, text: "Buy medicines only from licensed pharmacies." },
  { icon: AlertTriangle, text: "Report any side effects or suspicious medicines." },
  { icon: Users, text: "Keep medicines out of reach of children." },
];

const resultFields = [
  { icon: Pill, label: "Medicine Name", value: "Paracetamol Tablets IP 500mg" },
  { icon: ScanBarcode, label: "Batch Number", value: "PCT50023", copyable: true },
  { icon: Calendar, label: "Mfg. Date", value: "May 2024" },
  { icon: Calendar, label: "Expiry Date", value: "Apr 2026" },
  { icon: Factory, label: "Manufacturer", value: "MedLife Pharma" },
  { icon: Server, label: "Source", value: "CDSCO – NSQ Database" },
  { icon: Clock, label: "Last Updated", value: "20 May 2025, 10:30 AM" },
];

export default function CheckBatch() {
  const [activeTab, setActiveTab] = useState("batch");
  const [batchNumber, setBatchNumber] = useState("");
  const [showResult, setShowResult] = useState(true);
  const [copied, setCopied] = useState(false);

  const handleCopy = (value) => {
    navigator.clipboard?.writeText(value).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="min-h-screen bg-[#F7FAF8] text-slate-800 font-sans">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 sm:py-10">
        {/* Header */}
        <header className="relative mb-8 overflow-hidden">
          <h1 className="text-3xl sm:text-4xl font-extrabold text-emerald-800 tracking-tight">
            Check Batch
          </h1>
          <p className="text-slate-500 mt-1.5 text-sm sm:text-base">
            Enter batch details to verify medicine authenticity and safety
          </p>
        </header>

        {/* Top section: search card + how it works */}
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_320px] gap-5 mb-6">
          {/* Search by Batch Details */}
          <section className="bg-white rounded-2xl border border-emerald-900/5 shadow-sm p-6 sm:p-7 relative overflow-hidden">
            <div className="relative z-10 max-w-md">
              <h2 className="text-lg font-bold text-slate-900">
                Search by Batch Details
              </h2>
              <p className="text-sm text-slate-500 mt-1 mb-5">
                Enter any of the details below to check your medicine batch
              </p>

              {/* Tabs */}
              <div className="flex flex-wrap gap-2 mb-5">
                {tabs.map((tab) => {
                  const Icon = tab.icon;
                  const active = activeTab === tab.key;
                  return (
                    <button
                      key={tab.key}
                      onClick={() => setActiveTab(tab.key)}
                      className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-medium border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2 ${
                        active
                          ? "bg-emerald-700 border-emerald-700 text-white shadow-sm"
                          : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              <label
                htmlFor="batch-number"
                className="block text-sm font-semibold text-slate-800 mb-2"
              >
                {activeTab === "batch"
                  ? "Batch Number"
                  : activeTab === "barcode"
                  ? "Barcode / QR"
                  : "Medicine Name"}
              </label>
              <div className="relative mb-4">
                <ScanBarcode className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  id="batch-number"
                  type="text"
                  value={batchNumber}
                  onChange={(e) => setBatchNumber(e.target.value)}
                  placeholder={
                    activeTab === "batch"
                      ? "Enter batch number (e.g. PCT50023)"
                      : activeTab === "barcode"
                      ? "Scan or enter barcode / QR value"
                      : "Enter medicine name (e.g. Paracetamol)"
                  }
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 pl-10 pr-9 py-3 text-sm text-slate-700 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-transparent"
                />
                {batchNumber && (
                  <button
                    onClick={() => setBatchNumber("")}
                    aria-label="Clear input"
                    className="absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              <button
                onClick={() => setShowResult(true)}
                className="w-full flex items-center justify-center gap-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 transition-colors text-white font-semibold py-3 text-sm shadow-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2"
              >
                <Search className="w-4 h-4" />
                Check Batch
              </button>

              <div className="mt-4 flex items-center gap-2 bg-emerald-50 text-emerald-800 text-xs sm:text-sm rounded-lg px-3.5 py-2.5">
                <ShieldCheck className="w-4 h-4 shrink-0" />
                We verify your batch against official CDSCO – NSQ database
              </div>
            </div>

            {/* decorative package illustration */}
            <div className="hidden sm:block absolute right-4 bottom-4 w-40 opacity-90 select-none">
              <div className="relative w-32 h-40 bg-white border border-slate-200 rounded-md shadow-md mx-auto flex flex-col justify-start p-2">
                <span className="text-[10px] font-semibold text-slate-700 leading-tight">
                  Paracetamol
                  <br />
                  Tablets IP 500mg
                </span>
                <span className="text-[7px] text-slate-400 mt-3">
                  Batch. PCT50023
                  <br />
                  Mfg. 05/2024
                  <br />
                  Exp. 04/2026
                </span>
                <div className="absolute -bottom-3 -right-3 w-16 h-16 rounded-full border-4 border-emerald-700/70 flex items-center justify-center bg-white/70">
                  <CheckCircle2 className="w-7 h-7 text-emerald-700" />
                </div>
              </div>
            </div>
          </section>

          {/* How it works */}
          <aside className="bg-white rounded-2xl border border-emerald-900/5 shadow-sm p-6">
            <h3 className="text-base font-bold text-slate-900 mb-5">
              How it works?
            </h3>
            <ol className="space-y-5">
              {howItWorks.map((step, i) => {
                const Icon = step.icon;
                return (
                  <li key={i} className="flex gap-3">
                    <span className="shrink-0 w-9 h-9 rounded-full bg-emerald-50 flex items-center justify-center">
                      <Icon className="w-4.5 h-4.5 text-emerald-700" />
                    </span>
                    <div>
                      <p className="text-sm font-semibold text-slate-800">
                        {step.title}
                      </p>
                      <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
                        {step.desc}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ol>
          </aside>
        </div>

        {/* Bottom section: result + sidebar */}
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_320px] gap-5">
          {/* Batch Verification Result */}
          <section className="bg-white rounded-2xl border border-emerald-900/5 shadow-sm p-6 sm:p-7">
            <h3 className="text-base font-bold text-slate-900 mb-4">
              Batch Verification Result
            </h3>

            {showResult ? (
              <>
                <div className="flex items-start sm:items-center gap-4 bg-emerald-50/70 border border-emerald-100 rounded-xl p-4 sm:p-5 mb-5">
                  <span className="shrink-0 w-11 h-11 rounded-full bg-emerald-600 flex items-center justify-center">
                    <CheckCircle2 className="w-6 h-6 text-white" />
                  </span>
                  <div className="flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <p className="text-emerald-800 font-bold">
                        This Batch is Safe
                      </p>
                      <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-100 border border-emerald-200 rounded-full px-2.5 py-0.5">
                        Verified
                      </span>
                    </div>
                    <p className="text-sm text-slate-500 mt-0.5">
                      No recall or safety alert found for this batch.
                    </p>
                  </div>
                </div>

                <dl className="divide-y divide-slate-100">
                  {resultFields.map((field) => {
                    const Icon = field.icon;
                    return (
                      <div
                        key={field.label}
                        className="flex items-center justify-between py-3 gap-4"
                      >
                        <dt className="flex items-center gap-2 text-sm text-slate-500 shrink-0">
                          <Icon className="w-4 h-4 text-emerald-700" />
                          {field.label}
                        </dt>
                        <dd className="flex items-center gap-2 text-sm font-semibold text-slate-800 text-right">
                          {field.value}
                          {field.copyable && (
                            <button
                              onClick={() => handleCopy(field.value)}
                              aria-label={`Copy ${field.label}`}
                              className="text-slate-400 hover:text-emerald-700"
                            >
                              <Copy className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </dd>
                      </div>
                    );
                  })}
                </dl>
                {copied && (
                  <p className="text-xs text-emerald-700 mt-2">Copied!</p>
                )}

                <div className="mt-6 flex justify-center">
                  <button className="inline-flex items-center gap-2 rounded-xl border border-emerald-200 text-emerald-800 font-semibold text-sm px-5 py-2.5 hover:bg-emerald-50 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2">
                    <Download className="w-4 h-4" />
                    Download Report
                  </button>
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">
                Check a batch above to see verification results here.
              </p>
            )}
          </section>

          {/* Sidebar: report issue + safety tips */}
          <aside className="flex flex-col gap-5">
            <div className="bg-white rounded-2xl border border-emerald-900/5 shadow-sm p-6">
              <h3 className="text-base font-bold text-slate-900 mb-1.5">
                Can't find your batch?
              </h3>
              <p className="text-sm text-slate-500 mb-4 leading-relaxed">
                If you think this batch should not be listed as safe or you
                have any concerns, report it to us.
              </p>
              <button className="w-full flex items-center justify-center gap-2 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 font-semibold text-sm py-3 hover:bg-amber-100 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 focus-visible:ring-offset-2">
                <Flag className="w-4 h-4" />
                Report an Issue
              </button>
            </div>

            <div className="bg-white rounded-2xl border border-emerald-900/5 shadow-sm p-6">
              <h3 className="text-base font-bold text-slate-900 mb-4">
                Safety Tips
              </h3>
              <ul className="space-y-4">
                {safetyTips.map((tip, i) => {
                  const Icon = tip.icon;
                  return (
                    <li key={i} className="flex items-center gap-3">
                      <span className="shrink-0 w-8 h-8 rounded-full bg-emerald-50 flex items-center justify-center">
                        <Icon className="w-4 h-4 text-emerald-700" />
                      </span>
                      <span className="text-sm text-slate-600">
                        {tip.text}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </div>
          </aside>
        </div>

        {/* Footer */}
        <footer className="mt-6 bg-white rounded-2xl border border-emerald-900/5 shadow-sm px-6 py-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-sm text-slate-500">
          <span className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-700" />
            All data is sourced directly from CDSCO – India's official
            regulatory body.
          </span>
          <span>
            Have questions?{" "}
            <a href="#" className="text-emerald-700 font-semibold hover:underline">
              Contact Us
            </a>
          </span>
        </footer>
      </div>
    </div>
  );
}
