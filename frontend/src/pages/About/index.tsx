// P21 — About & Methodology  ·  /about
//
// Judges read this page, so every claim on it has to be one we can defend.
// Three rules shaped the copy:
//   I1 — the verdict is a deterministic registry lookup. AI reads the label; it
//        does not decide anything.
//   I2 — there is no "safe" state, and no green in the palette.
//   I7 — we only claim data sources we actually ingest.
import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  BellRing,
  BookOpen,
  Camera,
  ChevronDown,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  ScanBarcode,
  Search,
  Target,
  Users,
} from 'lucide-react';
import { Card, CardTitle } from '../../components/ui/Card';

const missionPoints = [
  { icon: Target, titleKey: 'mission.point1.title', descKey: 'mission.point1.desc' },
  { icon: AlertTriangle, titleKey: 'mission.point2.title', descKey: 'mission.point2.desc' },
  { icon: Users, titleKey: 'mission.point3.title', descKey: 'mission.point3.desc' },
];

// Deliberately neutral. These were rose and amber, which are the recalled and
// no-alert verdict colours (Invariant I2) — spending them on "alerts are
// published as PDFs" teaches the reader a colour code that means something
// specific elsewhere in the product, and weakens it where it counts. Nothing on
// this page is a verdict, so nothing on it wears a verdict colour.
const problemStats = [
  { valueKey: 'problem.stat1.value', labelKey: 'problem.stat1.label', icon: FileText },
  { valueKey: 'problem.stat2.value', labelKey: 'problem.stat2.label', icon: Search },
  { valueKey: 'problem.stat3.value', labelKey: 'problem.stat3.label', icon: BellRing },
];

const methodologySteps = [
  { icon: Camera, titleKey: 'methodology.step1.title', descKey: 'methodology.step1.desc' },
  { icon: Cpu, titleKey: 'methodology.step2.title', descKey: 'methodology.step2.desc' },
  { icon: Database, titleKey: 'methodology.step3.title', descKey: 'methodology.step3.desc' },
  { icon: BellRing, titleKey: 'methodology.step4.title', descKey: 'methodology.step4.desc' },
];

const dataSources = [
  { icon: Database, titleKey: 'dataSources.nsq.title', descKey: 'dataSources.nsq.desc' },
  { icon: FileText, titleKey: 'dataSources.source.title', descKey: 'dataSources.source.desc' },
  {
    icon: ScanBarcode,
    titleKey: 'dataSources.packaging.title',
    descKey: 'dataSources.packaging.desc',
  },
];

const faqs = [
  { qKey: 'faq.q1.question', aKey: 'faq.q1.answer' },
  { qKey: 'faq.q2.question', aKey: 'faq.q2.answer' },
  { qKey: 'faq.q3.question', aKey: 'faq.q3.answer' },
  { qKey: 'faq.q4.question', aKey: 'faq.q4.answer' },
];

function FaqItem({ question, answer }: { question: string; answer: string }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white transition-colors hover:border-brand-200">
      <h3>
        <button
          type="button"
          onClick={() => {
            setOpen((prev) => !prev);
          }}
          aria-expanded={open}
          aria-controls={panelId}
          className="flex w-full items-center justify-between gap-4 px-4 py-4 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-900"
        >
          <span className="text-sm font-semibold text-slate-800">{question}</span>
          <ChevronDown
            aria-hidden
            className={`size-5 shrink-0 text-brand-600 transition-transform duration-300 ${open ? 'rotate-180' : ''}`}
          />
        </button>
      </h3>
      {/* `hidden` when collapsed, not just zero-height. The grid-rows trick
          animates nicely but leaves the answer in the accessibility tree, so a
          screen reader read every answer whether or not it was open. */}
      <div
        id={panelId}
        hidden={!open}
        className="border-t border-slate-100 bg-slate-50/60 px-4 py-4"
      >
        <p className="text-sm leading-relaxed text-slate-700">{answer}</p>
      </div>
    </div>
  );
}

export default function About() {
  const { t } = useTranslation(undefined, { keyPrefix: 'about' });

  return (
    <div className="min-h-screen bg-slate-50 px-4 py-6 sm:px-6 sm:py-10">
      <div className="mx-auto max-w-5xl">
        {/* Hero */}
        {/* Tokens, not raw hexes. The amber in the old gradient was
          `rgba(251,191,36,…)` — the no-alert verdict hue used as decoration. */}
        <header className="relative mx-auto mb-10 max-w-4xl overflow-hidden rounded-3xl border border-brand-200 bg-linear-to-br from-brand-50 via-white to-brand-50 px-6 py-12 text-center shadow-[0_10px_35px_rgba(15,23,42,0.06)] sm:px-12 sm:py-16">
          <div
            aria-hidden
            className="pointer-events-none absolute -right-20 -top-24 size-72 rounded-full bg-brand-200/35 blur-3xl"
          />
          <span className="relative mb-5 inline-flex items-center gap-2 rounded-full bg-white/85 px-4 py-2 text-xs font-semibold text-brand-900 shadow-sm ring-1 ring-brand-200 backdrop-blur">
            <BookOpen aria-hidden className="size-3.5" />
            {t('hero.eyebrow')}
          </span>
          <h1 className="relative mb-4 text-4xl font-semibold tracking-tight text-brand-900 sm:text-5xl">
            {t('hero.title')}
          </h1>
          <p className="relative mx-auto max-w-2xl text-sm leading-relaxed text-slate-700 sm:text-base">
            {t('hero.subtitle')}
          </p>
        </header>

        {/* Mission */}
        <section className="mb-10">
          <h2 className="mb-4 text-lg font-semibold text-brand-900">{t('mission.missionTitle')}</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {missionPoints.map((point) => {
              const Icon = point.icon;
              return (
                <Card
                  key={point.titleKey}
                  className="border-slate-200 shadow-[0_4px_20px_rgba(15,23,42,0.05)]"
                >
                  <span className="mb-4 inline-flex size-10 items-center justify-center rounded-full bg-brand-50">
                    <Icon aria-hidden className="size-5 text-brand-900" />
                  </span>
                  <h3 className="mb-1.5 text-sm font-semibold text-brand-900">
                    {t(point.titleKey)}
                  </h3>
                  <p className="text-xs leading-relaxed text-slate-700">{t(point.descKey)}</p>
                </Card>
              );
            })}
          </div>
        </section>

        {/* The problem */}
        <section className="mb-10">
          <div className="mb-3 flex items-center gap-2">
            <AlertTriangle aria-hidden className="size-4 text-verdict-no-alert" />
            <CardTitle>{t('problem.title')}</CardTitle>
          </div>
          <p className="mb-6 max-w-3xl text-sm leading-relaxed text-slate-700">
            {t('problem.desc')}
          </p>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {problemStats.map((stat) => (
              <div
                key={stat.labelKey}
                className="rounded-2xl border border-slate-200 bg-white px-5 py-6 shadow-sm"
              >
                <span className="mb-5 inline-flex size-9 items-center justify-center rounded-lg bg-slate-100">
                  <stat.icon aria-hidden className="size-4.5 text-slate-600" />
                </span>
                {/* Not a number, so it does not get number styling — these read
                  "Monthly", "No search", "No channel". Sized as a statement. */}
                <p className="text-lg font-semibold tracking-tight text-brand-900">
                  {t(stat.valueKey)}
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{t(stat.labelKey)}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Methodology */}
        <section className="mb-10">
          <div className="mb-1.5 flex items-center gap-2">
            <BookOpen aria-hidden className="size-4 text-brand-900" />
            <h2 className="text-lg font-semibold text-brand-900">{t('methodology.title')}</h2>
          </div>
          <p className="mb-6 max-w-2xl text-sm text-slate-700">{t('methodology.subtitle')}</p>

          <ol className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {methodologySteps.map((step, index) => {
              const Icon = step.icon;
              return (
                <li
                  className="relative lg:after:absolute lg:after:left-full lg:after:top-10 lg:after:h-px lg:after:w-4 lg:after:bg-brand-200 last:lg:after:hidden"
                  key={step.titleKey}
                >
                  <Card className="relative h-full border-slate-200 p-5 shadow-[0_4px_20px_rgba(15,23,42,0.05)]">
                    <div className="mb-5 flex items-center justify-between">
                      <span className="flex size-10 items-center justify-center rounded-xl bg-brand-900 text-sm font-semibold text-white">
                        {index + 1}
                      </span>
                      <Icon aria-hidden className="size-5 text-brand-900" />
                    </div>
                    <h3 className="mb-2 text-sm font-semibold text-brand-900">
                      {t(step.titleKey)}
                    </h3>
                    <p className="text-xs leading-relaxed text-slate-700">{t(step.descKey)}</p>
                  </Card>
                </li>
              );
            })}
          </ol>
        </section>

        {/* Data sources — only what we actually ingest (I7) */}
        <Card className="mb-10 shadow-[0_4px_20px_rgba(15,23,42,0.05)]">
          <CardTitle>{t('dataSources.title')}</CardTitle>
          <p className="mb-6 mt-1.5 max-w-2xl text-sm text-slate-700">
            {t('dataSources.subtitle')}
          </p>

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">
            {dataSources.map((source) => {
              const Icon = source.icon;
              return (
                <div key={source.titleKey} className="flex gap-3">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand-50">
                    <Icon aria-hidden className="size-4 text-brand-900" />
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold text-slate-800">{t(source.titleKey)}</h3>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-700">
                      {t(source.descKey)}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>

        {/* Limitations — amber, and deliberately not softened (I2, I6) */}
        <Card className="mb-10 border-verdict-no-alert-border bg-verdict-no-alert-bg">
          <div className="mb-2 flex items-center gap-2">
            <AlertTriangle aria-hidden className="size-4 text-verdict-no-alert" />
            <h2 className="text-sm font-semibold text-brand-900">{t('disclaimer.title')}</h2>
          </div>
          <p className="max-w-3xl text-xs leading-relaxed text-slate-700">{t('disclaimer.desc')}</p>
        </Card>

        {/* FAQ */}
        <section className="mb-10">
          <CardTitle>{t('faq.title')}</CardTitle>
          <div className="mt-4 space-y-3">
            {faqs.map((faq) => (
              <FaqItem key={faq.qKey} question={t(faq.qKey)} answer={t(faq.aKey)} />
            ))}
          </div>
        </section>

        {/* Contact */}
        <section className="relative isolate overflow-hidden rounded-3xl bg-brand-900 p-6 text-center text-white shadow-[0_12px_35px_rgba(6,78,59,0.25)] sm:p-10">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(circle_at_85%_15%,var(--color-brand-500)_0%,transparent_38%)] opacity-35"
          />
          <h2 className="mb-1.5 text-lg font-semibold">{t('contact.title')}</h2>
          <p className="mx-auto mb-5 max-w-md text-sm leading-relaxed text-brand-100">
            {t('contact.desc')}
          </p>
          <a
            href="https://cdsco.gov.in/opencms/opencms/en/Home/"
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-white px-6 py-3 text-sm font-semibold text-brand-900 shadow-lg shadow-black/10 transition hover:bg-brand-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            <ExternalLink aria-hidden className="size-4" />
            {t('contact.cdscoLink')}
          </a>
        </section>

        <footer className="mt-6 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-6 py-4 text-sm text-slate-700">
          <FileText aria-hidden className="size-4 shrink-0 text-slate-400" />
          {t('footer.dataSource')}
        </footer>
      </div>
    </div>
  );
}
