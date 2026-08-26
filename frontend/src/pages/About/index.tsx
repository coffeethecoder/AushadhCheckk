// P21 — About & Methodology  ·  /about
//
// Judges read this page, so every claim on it has to be one we can defend.
// Three rules shaped the copy:
//   I1 — the verdict is a deterministic registry lookup. AI reads the label; it
//        does not decide anything.
//   I2 — there is no "safe" state, and no green in the palette.
//   I7 — we only claim data sources we actually ingest.
import { useState } from 'react';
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

const problemStats = [
  {
    valueKey: 'problem.stat1.value',
    labelKey: 'problem.stat1.label',
    icon: FileText,
    className: 'border-rose-200 bg-rose-50',
    iconClassName: 'bg-rose-100 text-rose-700',
  },
  {
    valueKey: 'problem.stat2.value',
    labelKey: 'problem.stat2.label',
    icon: Search,
    className: 'border-amber-200 bg-amber-50',
    iconClassName: 'bg-amber-100 text-amber-700',
  },
  {
    valueKey: 'problem.stat3.value',
    labelKey: 'problem.stat3.label',
    icon: BellRing,
    className: 'border-slate-200 bg-slate-100',
    iconClassName: 'bg-slate-200 text-slate-700',
  },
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

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 transition-shadow hover:shadow-sm">
      <button
        type="button"
        onClick={() => {
          setOpen((prev) => !prev);
        }}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-4 py-4 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
      >
        <span className="text-sm font-semibold text-slate-800">{question}</span>
        <ChevronDown
          aria-hidden
          className={`size-5 shrink-0 text-emerald-600 transition-transform duration-300 ${open ? 'rotate-180' : ''}`}
        />
      </button>
      <div className={`grid transition-[grid-template-rows] duration-300 ${open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}>
        <div className="overflow-hidden">
          <p className="pb-4 pr-6 text-sm leading-relaxed text-slate-700">{answer}</p>
        </div>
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
      <header className="relative mx-auto mb-10 max-w-4xl overflow-hidden rounded-3xl border border-emerald-200 bg-[radial-gradient(circle_at_top_right,_rgba(251,191,36,0.24),_transparent_38%),linear-gradient(135deg,_#ecfdf5_0%,_#f8fafc_58%,_#fff7ed_100%)] px-6 py-12 text-center shadow-[0_10px_35px_rgba(15,23,42,0.08)] sm:px-12 sm:py-16">
        <div aria-hidden className="absolute -left-16 -top-20 size-56 rounded-full border-[24px] border-white/40" />
        <span className="relative mb-5 inline-flex items-center gap-2 rounded-full bg-white/80 px-4 py-2 text-xs font-semibold text-brand-900 shadow-sm ring-1 ring-emerald-200 backdrop-blur">
          <BookOpen aria-hidden className="size-3.5" />
          {t('hero.eyebrow')}
        </span>
        <h1 className="relative mb-4 text-4xl font-semibold tracking-tight text-brand-900 sm:text-5xl">
          {t('hero.title')}
        </h1>
        <p className="relative mx-auto max-w-2xl text-sm leading-relaxed text-slate-700 sm:text-base">{t('hero.subtitle')}</p>
      </header>

      {/* Mission */}
      <section className="mb-10 grid grid-cols-1 gap-4 sm:grid-cols-3">
        {missionPoints.map((point) => {
          const Icon = point.icon;
          return (
            <Card key={point.titleKey} className="border-slate-200 shadow-[0_4px_20px_rgba(15,23,42,0.05)]">
              <span className="mb-4 inline-flex size-10 items-center justify-center rounded-full bg-brand-50">
                <Icon aria-hidden className="size-5 text-brand-900" />
              </span>
              <h2 className="mb-1.5 text-sm font-semibold text-brand-900">{t(point.titleKey)}</h2>
              <p className="text-xs leading-relaxed text-slate-700">{t(point.descKey)}</p>
            </Card>
          );
        })}
      </section>

      {/* The problem */}
      <section className="mb-10">
        <div className="mb-3 flex items-center gap-2">
          <AlertTriangle aria-hidden className="size-4 text-verdict-no-alert" />
          <CardTitle>{t('problem.title')}</CardTitle>
        </div>
        <p className="mb-6 max-w-3xl text-sm leading-relaxed text-slate-700">{t('problem.desc')}</p>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {problemStats.map((stat) => (
            <div key={stat.labelKey} className={`rounded-2xl border px-5 py-6 shadow-sm ${stat.className}`}>
              <stat.icon aria-hidden className={`mb-5 size-5 rounded-lg p-1 ${stat.iconClassName}`} />
              <p className="text-2xl font-semibold text-brand-900">{t(stat.valueKey)}</p>
              <p className="mt-2 text-xs leading-snug text-slate-700">{t(stat.labelKey)}</p>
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
              <li className="relative lg:after:absolute lg:after:left-full lg:after:top-10 lg:after:h-px lg:after:w-4 lg:after:bg-emerald-200 last:lg:after:hidden" key={step.titleKey}>
                <Card className="relative h-full border-slate-200 p-5 shadow-[0_4px_20px_rgba(15,23,42,0.05)]">
                  <div className="mb-5 flex items-center justify-between">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-brand-900 text-sm font-semibold text-white">
                    {index + 1}
                  </span>
                    <Icon aria-hidden className="size-5 text-brand-900" />
                  </div>
                  <h3 className="mb-2 text-sm font-semibold text-brand-900">{t(step.titleKey)}</h3>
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
        <p className="mb-6 mt-1.5 max-w-2xl text-sm text-slate-700">{t('dataSources.subtitle')}</p>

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
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(circle_at_85%_15%,_rgba(52,211,153,0.35),_transparent_34%)]" />
        <h2 className="mb-1.5 text-lg font-semibold">{t('contact.title')}</h2>
        <p className="mx-auto mb-5 max-w-md text-sm leading-relaxed text-emerald-100">
          {t('contact.desc')}
        </p>
        <a
          href="https://cdsco.gov.in/opencms/opencms/en/Home/"
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-white px-6 py-3 text-sm font-semibold text-brand-900 shadow-lg shadow-black/10 transition hover:bg-emerald-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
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
