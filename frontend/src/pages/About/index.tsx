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
  { valueKey: 'problem.stat1.value', labelKey: 'problem.stat1.label' },
  { valueKey: 'problem.stat2.value', labelKey: 'problem.stat2.label' },
  { valueKey: 'problem.stat3.value', labelKey: 'problem.stat3.label' },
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
    <div className="border-b border-slate-100 last:border-b-0">
      <button
        type="button"
        onClick={() => {
          setOpen((prev) => !prev);
        }}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-4 rounded py-4 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
      >
        <span className="text-sm font-semibold text-slate-800">{question}</span>
        <ChevronDown
          aria-hidden
          className={`size-4 shrink-0 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open && <p className="pb-4 pr-6 text-sm leading-relaxed text-slate-600">{answer}</p>}
    </div>
  );
}

export default function About() {
  const { t } = useTranslation(undefined, { keyPrefix: 'about' });

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
      {/* Hero */}
      <header className="mx-auto mb-10 max-w-2xl text-center">
        <span className="mb-4 inline-flex items-center gap-2 rounded-full bg-brand-50 px-3.5 py-1.5 text-xs font-semibold text-brand-900">
          <BookOpen aria-hidden className="size-3.5" />
          {t('hero.eyebrow')}
        </span>
        <h1 className="mb-3 text-3xl font-semibold tracking-tight text-brand-900 sm:text-4xl">
          {t('hero.title')}
        </h1>
        <p className="text-sm leading-relaxed text-slate-600 sm:text-base">{t('hero.subtitle')}</p>
      </header>

      {/* Mission */}
      <section className="mb-10 grid grid-cols-1 gap-4 sm:grid-cols-3">
        {missionPoints.map((point) => {
          const Icon = point.icon;
          return (
            <Card key={point.titleKey}>
              <span className="mb-4 inline-flex size-10 items-center justify-center rounded-full bg-brand-50">
                <Icon aria-hidden className="size-5 text-brand-900" />
              </span>
              <h2 className="mb-1.5 text-sm font-semibold text-brand-900">{t(point.titleKey)}</h2>
              <p className="text-xs leading-relaxed text-slate-600">{t(point.descKey)}</p>
            </Card>
          );
        })}
      </section>

      {/* The problem */}
      <Card className="mb-10">
        <div className="mb-3 flex items-center gap-2">
          <AlertTriangle aria-hidden className="size-4 text-verdict-no-alert" />
          <CardTitle>{t('problem.title')}</CardTitle>
        </div>
        <p className="mb-6 max-w-3xl text-sm leading-relaxed text-slate-600">{t('problem.desc')}</p>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {problemStats.map((stat) => (
            <div key={stat.labelKey} className="rounded-xl bg-slate-50 px-4 py-5 text-center">
              <p className="text-2xl font-semibold text-brand-900">{t(stat.valueKey)}</p>
              <p className="mt-1 text-xs leading-snug text-slate-600">{t(stat.labelKey)}</p>
            </div>
          ))}
        </div>
      </Card>

      {/* Methodology */}
      <section className="mb-10">
        <div className="mb-1.5 flex items-center gap-2">
          <BookOpen aria-hidden className="size-4 text-brand-900" />
          <h2 className="text-lg font-semibold text-brand-900">{t('methodology.title')}</h2>
        </div>
        <p className="mb-6 max-w-2xl text-sm text-slate-600">{t('methodology.subtitle')}</p>

        <ol className="space-y-4">
          {methodologySteps.map((step, index) => {
            const Icon = step.icon;
            return (
              <li key={step.titleKey}>
                <Card className="flex gap-4">
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-brand-900 text-sm font-semibold text-white">
                    {index + 1}
                  </span>
                  <div>
                    <div className="mb-1 flex items-center gap-2">
                      <Icon aria-hidden className="size-4 text-brand-900" />
                      <h3 className="text-sm font-semibold text-brand-900">{t(step.titleKey)}</h3>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-600">{t(step.descKey)}</p>
                  </div>
                </Card>
              </li>
            );
          })}
        </ol>
      </section>

      {/* Data sources — only what we actually ingest (I7) */}
      <Card className="mb-10">
        <CardTitle>{t('dataSources.title')}</CardTitle>
        <p className="mb-6 mt-1.5 max-w-2xl text-sm text-slate-600">{t('dataSources.subtitle')}</p>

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
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-600">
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
      <Card className="mb-10">
        <CardTitle>{t('faq.title')}</CardTitle>
        <div className="mt-4">
          {faqs.map((faq) => (
            <FaqItem key={faq.qKey} question={t(faq.qKey)} answer={t(faq.aKey)} />
          ))}
        </div>
      </Card>

      {/* Contact */}
      <section className="rounded-xl bg-brand-900 p-6 text-center text-white sm:p-8">
        <h2 className="mb-1.5 text-lg font-semibold">{t('contact.title')}</h2>
        <p className="mx-auto mb-5 max-w-md text-sm leading-relaxed text-brand-100">
          {t('contact.desc')}
        </p>
        <a
          href="https://cdsco.gov.in/opencms/opencms/en/Home/"
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-white/40 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
        >
          <ExternalLink aria-hidden className="size-4" />
          {t('contact.cdscoLink')}
        </a>
      </section>

      <footer className="mt-6 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-6 py-4 text-sm text-slate-600">
        <FileText aria-hidden className="size-4 shrink-0 text-slate-400" />
        {t('footer.dataSource')}
      </footer>
    </div>
  );
}
