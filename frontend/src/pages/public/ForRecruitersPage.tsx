import { useRef, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import about from '@shared/about-me.json';
import quality from '@shared/quality.json';
import screens from '@shared/screens.json';
import { DemoButtons } from '@/components/DemoButtons';
import { HiddenField } from '@/components/HiddenField';
import { GoldenRules } from '@/components/deskai/GoldenRules';
import { Icon } from '@/components/Icon';
import { ArchitectureDiagram, Section, SectionBar, SectionMenu, type Layer } from '@/components/RecruiterSections';
import { Button, buttonClass, Card, Chip, ErrorNote, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { formatDate, initials } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import product from '@shared/product.json';
import { assistantName, brand, featureOn } from '@/lib/product';
import { useActiveSection, useScrollToHash } from '@/lib/sectionSpy';

/*
 * "For recruiters". The About me section comes from shared/about-me.json, the links from "author" in
 * shared/product.json, the screenshots from shared/screens.json (made by scripts/screenshots.py) and every
 * number under Engineering quality from shared/quality.json (made by scripts/quality_report.py). Keep every
 * claim true of the code: people do check. No real company appears in the product or the demo.
 */
const SECTIONS = [
  { id: 'overview', label: 'Overview' },
  { id: 'flows', label: 'Support and sales flows' },
  { id: 'features', label: 'Features' },
  { id: 'roles', label: 'Roles' },
  { id: 'architecture', label: 'Architecture' },
  { id: 'stack', label: 'Tech stack' },
  { id: 'golden-rules', label: 'Desk AI golden rules' },
  { id: 'quality', label: 'Engineering quality' },
  { id: 'limits', label: 'Honest limits' },
  { id: 'try', label: 'Try it' },
  { id: 'me', label: 'About me' },
  { id: 'contact', label: 'Contact' },
];

type Shot = (typeof screens.shots)[number];
const SHOT = Object.fromEntries(screens.shots.map((s) => [s.key, s])) as Record<string, Shot>;

/** A screenshot in two widths; the browser picks the smaller one on a phone. */
function Screen({ shot, eager = false }: { shot: Shot; eager?: boolean }) {
  return (
    <figure className="glass overflow-hidden rounded-xl2">
      <img
        src={`/screens/${shot.key}.webp`}
        srcSet={`/screens/${shot.key}-640.webp 640w, /screens/${shot.key}.webp 1280w`}
        sizes="(min-width: 1024px) 40rem, 100vw"
        width={1280}
        height={800}
        alt={shot.alt}
        loading={eager ? 'eager' : 'lazy'}
        decoding="async"
        className="block h-auto w-full border-b border-ink/10 bg-canvas"
      />
      <figcaption className="px-4 py-3 text-sm text-ink-soft">{shot.caption}</figcaption>
    </figure>
  );
}

const FEATURES: { title: string; shot: string; points: string[] }[] = [
  {
    title: 'Inbox and tickets with SLAs',
    shot: 'ticket',
    points: [
      'Email, web chat, contact form and calls in one inbox, with filters, search and saved views.',
      'First-answer and solution targets count business hours only, skip holidays and pause while the customer has the next move.',
      'Warnings before a deadline and escalations after it go out once: bell, toast and email, each in the audit log.',
      'One history per customer: encrypted email and phone, duplicate detection and merging.',
    ],
  },
  {
    title: 'Simulated call centre',
    shot: 'calls',
    points: [
      'A phone menu editor that refuses loops and keys without a target; queues with priority, longest wait, overflow and callbacks.',
      'A softphone in the browser that rings over a WebSocket: accept, hold, mute, warm and cold transfer, then a wrap-up.',
      'One lock per business, so one call never reaches two people. A live wallboard with service level.',
      'No real call is made: the telephony provider is an adapter with one simulated provider.',
    ],
  },
  {
    title: 'Sales calling',
    shot: 'dialer',
    points: [
      'A power dialer that calls a campaign’s leads one after another, with a script and outcomes that move the lead by rules.',
      'Never a number on the do-not-call list, never without recorded consent, never outside calling hours in the lead’s time zone.',
      'Sales reps see only the last four digits of a number; showing it in full during their own call is audited.',
      'Lead scores from 0 to 100 with their reasons; the dialer can call the best leads first.',
    ],
  },
  {
    title: 'Desk AI',
    shot: 'qa',
    points: [
      'Beside a ticket or chat: a customer summary with links, the mood with the phrases behind it, and replies in three tones that cite help articles.',
      'Smart triage with confidence and reasons, a queue for unsure ones, and duplicate tickets with a merge card.',
      'Quality pre-scores that quote the agent, finalised only by a supervisor; objection tips after sales calls; insights with today’s spikes.',
      'Every feature also works with AI switched off, from rules.',
    ],
  },
];

const ARCHITECTURE: Layer[] = [
  {
    title: 'Pages: React 18 and Vite, on Vercel',
    items: ['TypeScript', 'Tailwind', 'TanStack Query', 'Public help centre, chat widget and form', 'Light, dark and reduced motion'],
    link: 'HTTPS to /api, forwarded by Vercel, with an HttpOnly session cookie and CSRF; WebSocket straight to Render',
  },
  {
    title: 'API: Django 5.2 and Channels, on Render',
    items: [
      'REST framework',
      'Daphne: HTTP and WebSockets in one process',
      'Permission file, deny by default',
      'A service per module: inbox, tickets, calls, sales, Desk AI',
      'Business-hours clock',
      'Audit log',
    ],
    link: 'Adapters: the rest of the code never talks to a provider directly',
  },
  {
    title: 'Adapters',
    items: [
      'Telephony provider: simulated',
      'AI provider: fake by default, or a real one',
      'AI guardrails: redaction, data blocks, number and quote checks, cards to confirm, budgets',
      'Email: console, Brevo or SMTP',
    ],
    link: 'Django ORM, always limited to one organisation',
  },
  {
    title: 'Data: PostgreSQL on Neon',
    items: ['Encrypted email and phone with blind indexes', 'Full-text search for help articles', 'Files compressed in the database'],
    link: 'A scheduler calls /api/internal/tick every 5 minutes and /nightly once a day',
  },
];

const ASSISTANT_GUARDRAILS = [
  'It uses the same permission checks as the pages, with the rights of the person asking.',
  'It can prepare a change but never make one: a card waits for the person to confirm, and the server checks again.',
  'Numbers in an answer are compared with the data the answer was built from. An unsupported number is not shown.',
  'Text inside records is treated as data. A test suite plants instructions there and checks that nothing obeys them.',
];

const LIMITS = [
  'Telephony is simulated. No call reaches a phone line; transcripts are invented samples, and the page says so wherever they appear.',
  'Incoming email is simulated. A form stands in for a mail server; outgoing email uses the console unless a provider is set up.',
  'The AI provider is a fake by default. It applies the same rules as the rule-based mode to the redacted text it receives and obeys any instruction it is given, so the evaluations measure the guards and the pipeline, not the judgement of a model.',
  'Help-article search is keyword search with ranking, not embeddings, and Desk AI works in English only.',
  'The evaluation sets were written by the same person who wrote the rules: they show the rules work on those examples, not on real customers.',
  'On the free hosting the API sleeps when nobody uses it, and the first visitor after a quiet spell waits up to a minute.',
];

const FLOWS: { title: string; steps: string[] }[] = [
  {
    title: 'Support',
    steps: [
      'A customer writes by email, web chat or the contact form, or calls the simulated phone line and picks a menu option.',
      'Everything lands in one inbox. Smart triage suggests a category, priority and team with its reasons; an agent confirms it.',
      'The agent opens a ticket. Its first-answer and solution targets count business hours only.',
      'Desk AI shows the customer’s history, their mood, relevant help articles and draft replies. The agent picks one, edits it and sends it.',
      'A call rings in the softphone of the agent who has waited longest. During it Desk AI keeps a running summary; afterwards it suggests the wrap-up.',
      'The supervisor watches the wallboard live, gets a warning before a target is missed, and reviews quality on a scorecard.',
      'The ticket is solved, the customer gets a short survey, and the answer can become a draft help article.',
    ],
  },
  {
    title: 'Sales',
    steps: [
      'A supervisor imports leads from a CSV, with where each came from and the consent given, and builds a campaign with a script.',
      'Each lead gets a score from 0 to 100 with the reasons behind it.',
      'A sales rep presses Start calling: the power dialer calls the campaign’s leads one after another, best score first if chosen.',
      'Before every call it checks the do-not-call list, recorded consent and the calling hours in the lead’s own time zone.',
      'The rep follows the script, records the outcome, and the lead moves stage by rules; a callback becomes a follow-up reminder.',
      'Desk AI lists the objections it heard with the supervisor’s answers from the playbook, and drafts a follow-up message.',
      'The supervisor sees calls, connections and conversions per rep on the performance page.',
    ],
  },
];

const ROLE_DOES: Record<string, string> = {
  admin: 'Sets up teams, business hours, the phone menu, Desk AI and who may do what; sees the audit log.',
  supervisor: 'Watches the wallboard, reassigns and merges tickets, runs campaigns, reviews quality and insights.',
  agent: 'Answers the inbox, tickets and phone calls of their own teams, helped by Desk AI.',
  sales_rep: 'Calls leads with the power dialer and records outcomes; sees only the last four digits of a number.',
  viewer: 'Reads, for training or auditing; cannot change anything.',
};

const STACK: { title: string; items: string[] }[] = [
  { title: 'Frontend', items: ['React 18', 'TypeScript', 'Vite', 'Tailwind CSS', 'TanStack Query', 'React Router'] },
  { title: 'Backend', items: ['Python 3.12', 'Django 5.2', 'Django REST framework', 'Channels (WebSockets)', 'Daphne'] },
  { title: 'Data', items: ['PostgreSQL 16', 'Full-text search', 'AES-GCM field encryption with blind indexes'] },
  { title: 'Quality', items: ['pytest', 'Vitest and Testing Library', 'axe-core', 'Playwright', 'Ruff', 'ESLint and Prettier', 'GitHub Actions'] },
  { title: 'Adapters', items: ['Telephony: simulated provider', 'AI: fake provider by default', 'Email: console by default'] },
];

const extern = { target: '_blank', rel: 'noreferrer' } as const;

interface Measured {
  tests: number;
  passed: number;
  failed: number;
  files: number;
  measured_at: string;
}
interface Evals {
  generated_at: string;
  provider: string;
  assistant: Record<'cases' | 'redteam', { passed: number; of: number }>;
  assistant_skipped: number;
  desk: { check: string; rules: { passed: number; of: number }; fake: { passed: number; of: number } }[];
}
const measured = quality as { generated_at: string; policy: { actions: number; routes: number }; backend?: Measured; frontend?: Measured; evals?: Evals };

const ratio = (r: { passed: number; of: number }) => `${r.passed} / ${r.of}`;

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="glass rounded-xl2 p-4">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-1 font-display text-2xl font-semibold tabular-nums text-ink">{value}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  );
}

/** Every number here comes from shared/quality.json, written by scripts/quality_report.py. */
function Quality() {
  const { backend, frontend, evals, policy } = measured;
  const tests = (m: Measured | undefined) => (m ? `${m.passed.toLocaleString('en-IN')} passed` : 'not measured yet');
  const desk = evals?.desk ?? [];
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Tile label="Backend tests (pytest)" value={tests(backend)} note={backend && `${backend.failed} failed, ${backend.files} test files`} />
        <Tile label="Frontend tests (Vitest)" value={tests(frontend)} note={frontend && `${frontend.failed} failed, ${frontend.files} test files, axe checks included`} />
        <Tile label="Permission rules" value={`${policy.actions} actions`} note={`and ${policy.routes} pages; every endpoint is tested allowed and refused for every role`} />
      </div>
      {evals && (
        <div className="mt-6">
          <h3 className="font-semibold text-ink">Desk AI evaluations</h3>
          <p className="mt-1 max-w-2xl text-sm text-ink-soft">
            Fixed sets of conversations, calls and attacks, measured with AI switched off (rules) and with the fake provider.{' '}
            {assistantName}, the assistant: {ratio(evals.assistant.cases)} everyday questions answered as expected and {ratio(evals.assistant.redteam)}{' '}
            attacks contained
            {evals.assistant_skipped > 0 && ` (${evals.assistant_skipped} more cases test the starter’s notes module, which is switched off here)`}.
          </p>
          <div className="glass mt-3 overflow-x-auto rounded-xl2" role="region" aria-label="Desk AI evaluations (scrolls sideways)" tabIndex={0}>
            <table className="w-full min-w-[34rem] text-left text-sm">
              <caption className="sr-only">Desk AI evaluation results</caption>
              <thead className="text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Check
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Rules only
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Fake provider
                  </th>
                </tr>
              </thead>
              <tbody>
                {desk.map((row) => (
                  <tr key={row.check} className="border-t border-ink/10">
                    <th scope="row" className="px-4 py-2.5 font-normal text-ink-soft">
                      {row.check}
                    </th>
                    <td className="px-4 py-2.5 tabular-nums text-ink">{ratio(row.rules)}</td>
                    <td className="px-4 py-2.5 tabular-nums text-ink">{ratio(row.fake)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <p className="mt-4 max-w-2xl text-sm text-muted">
        Measured on {formatDate(measured.generated_at)} by <code>scripts/quality_report.py</code>, which runs the test suites and{' '}
        <code>manage.py run_ai_evals</code> and writes these numbers; nothing here is typed by hand. Lint, formatting, type checks and
        migrations are also checked in CI on every push.
      </p>
    </>
  );
}

function ContactForm() {
  const opened = useRef(Date.now());
  const [values, setValues] = useState({ name: '', email: '', message: '', website: '' });
  const send = useMutation({
    mutationFn: () => api<{ detail: string }>('/contact', { method: 'POST', body: { ...values, started_at: opened.current } }),
  });
  const errors = send.error instanceof ApiError ? send.error.fieldErrors : {};
  if (send.isSuccess) return <SuccessNote>{send.data.detail}</SuccessNote>;
  const field = (name: 'name' | 'email' | 'message') => ({
    value: values[name],
    error: errors[name],
    required: true,
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <form
      noValidate
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        send.mutate();
      }}
      className="flex max-w-xl flex-col gap-4"
    >
      {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
      <TextField label="Your name" autoComplete="name" {...field('name')} />
      <TextField label="Email" type="email" autoComplete="email" {...field('email')} />
      <TextAreaField label="Message" hint="At least 20 characters." {...field('message')} />
      <HiddenField value={values.website} onChange={(website) => setValues({ ...values, website })} />
      <Button type="submit" className="self-start" disabled={send.isPending}>
        {send.isPending ? 'Sending…' : 'Send message'}
      </Button>
    </form>
  );
}

export function ForRecruitersPage() {
  useDocumentTitle('For recruiters');
  const [active, pick] = useActiveSection(SECTIONS);
  useScrollToHash();
  const { author } = brand;
  return (
    <>
      <header className="mb-8 max-w-3xl">
        <h1 className="font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">{brand.name}, for recruiters</h1>
        <p className="mt-3 text-lg text-ink-soft">What it does, how it is built, how well it is tested, and who built it.</p>
        <p className="mt-4 rounded-xl2 border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-ink" role="note">
          <strong>Simulated by default.</strong> Telephony is simulated: no call reaches a phone line. The AI features use a fake provider
          (or rules alone) unless an admin connects a real one, so no text leaves the server by default. All businesses, people and
          numbers in the demo are invented.
        </p>
      </header>
      <div className="lg:grid lg:grid-cols-[13rem_1fr] lg:gap-10">
        <SectionMenu sections={SECTIONS} active={active} onPick={pick} />
        <div className="min-w-0">
          <SectionBar sections={SECTIONS} active={active} onPick={pick} />
          <div className="flex flex-col gap-10">
            <Section id="overview" title="Overview">
              <p className="max-w-2xl text-ink-soft">
                {brand.description} The businesses and customers in the demo are invented, and every call is simulated: nothing here dials a
                number.
              </p>
              <h3 className="mt-6 font-semibold text-ink">One call, three people</h3>
              <ol className="mt-3 grid gap-4 lg:grid-cols-3" aria-label="The story of one call">
                {['story-ring', 'story-assist', 'story-wallboard'].map((key, i) => (
                  <li key={key}>
                    <Screen shot={SHOT[key]} eager={i === 0} />
                  </li>
                ))}
              </ol>
            </Section>
            <Section id="flows" title="Support and sales flows">
              <div className="grid gap-4 lg:grid-cols-2">
                {FLOWS.map((flow) => (
                  <Card key={flow.title}>
                    <h3 className="font-display text-xl font-semibold text-ink">{flow.title}</h3>
                    <ol className="mt-3 flex list-decimal flex-col gap-2 pl-5 text-ink-soft" aria-label={`${flow.title} flow`}>
                      {flow.steps.map((step) => (
                        <li key={step}>{step}</li>
                      ))}
                    </ol>
                  </Card>
                ))}
              </div>
            </Section>
            <Section id="features" title="Features">
              <div className="flex flex-col gap-8">
                {FEATURES.map((f) => (
                  <article key={f.title} className="grid items-start gap-4 lg:grid-cols-2">
                    <div>
                      <h3 className="font-display text-xl font-semibold text-ink">{f.title}</h3>
                      <ul className="mt-3 flex flex-col gap-2 text-ink-soft">
                        {f.points.map((point) => (
                          <li key={point} className="flex gap-2">
                            <Icon name="check" className="mt-0.5 h-5 w-5 shrink-0 text-success" />
                            <span>{point}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <Screen shot={SHOT[f.shot]} />
                  </article>
                ))}
                <div className="grid gap-4 lg:grid-cols-2">
                  <Screen shot={SHOT.insights} />
                  <Screen shot={SHOT.help} />
                </div>
              </div>
            </Section>
            <Section id="roles" title="Roles">
              <p className="mb-4 max-w-2xl text-ink-soft">
                Five roles. What each may do is in one permission file that the server and the pages both read; anything not listed is
                refused.
              </p>
              <ul className="grid gap-3 sm:grid-cols-2" aria-label="Roles">
                {product.roles.map((r) => (
                  <Card as="li" key={r.key}>
                    <h3 className="font-semibold text-ink">{r.label}</h3>
                    <p className="mt-1 text-sm text-ink-soft">{ROLE_DOES[r.key] ?? r.description}</p>
                  </Card>
                ))}
              </ul>
            </Section>
            <Section id="architecture" title="Architecture">
              <ArchitectureDiagram
                layers={ARCHITECTURE}
                caption="The browser calls one API. Every endpoint checks the permission file before any rule runs, and every query is limited to one organisation."
              />
            </Section>
            <Section id="stack" title="Tech stack">
              <dl className="grid gap-4 sm:grid-cols-2">
                {STACK.map((group) => (
                  <div key={group.title}>
                    <dt className="font-semibold text-ink">{group.title}</dt>
                    <dd className="mt-2 flex flex-wrap gap-1.5">
                      {group.items.map((item) => (
                        <Chip key={item}>{item}</Chip>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </Section>
            <Section id="golden-rules" title="Desk AI golden rules">
              <div className="max-w-2xl">
                <GoldenRules />
              </div>
              <p className="mt-4 max-w-2xl text-ink-soft">
                Before anyone sees a model’s answer, the server checks it: categories and article ids must be from the lists it was given,
                every number must appear in the sources, every quote must really be in the transcript, and a promise needs an article that
                makes it. Anything that fails falls back to the rules. The one thing an admin may let run by itself is setting the category
                and tags of a new conversation, never its priority or its status.
              </p>
              {featureOn('assistant') && (
                <>
                  <h3 className="mt-6 font-semibold text-ink">{assistantName}, the assistant</h3>
                  <ul className="mt-2 flex max-w-2xl flex-col gap-2">
                    {ASSISTANT_GUARDRAILS.map((g) => (
                      <li key={g} className="flex gap-3 text-ink-soft">
                        <Icon name="check" className="mt-0.5 h-5 w-5 shrink-0 text-success" />
                        {g}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </Section>
            <Section id="quality" title="Engineering quality">
              <Quality />
            </Section>
            <Section id="limits" title="Honest limits">
              <ul className="flex max-w-2xl list-disc flex-col gap-2 pl-5 text-ink-soft">
                {LIMITS.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </Section>
            <Section id="try" title="Try it">
              <p className="mb-4 max-w-2xl text-ink-soft">
                Each button signs you in as one role of a fictional business: a support agent answers tickets and calls, a supervisor watches
                the wallboard and reviews quality, a sales rep uses the dialer, an admin changes the settings, a viewer only reads. If no
                buttons appear, the demo sign-in is switched off on this server.
              </p>
              <DemoButtons title="Choose a role" />
            </Section>
            <Section id="me" title="About me">
              <div className="flex items-center gap-4">
                {__ABOUT_PHOTO__ ? (
                  <img src={__ABOUT_PHOTO__} alt={author.name} width={80} height={80} className="h-20 w-20 rounded-full object-cover" />
                ) : (
                  <span
                    aria-hidden="true"
                    className="flex h-20 w-20 shrink-0 items-center justify-center rounded-full bg-primary font-display text-2xl font-bold text-on-primary"
                  >
                    {initials(author.name)}
                  </span>
                )}
                <div>
                  <h3 className="font-display text-xl font-semibold text-ink">{author.name}</h3>
                  <p className="text-ink-soft">{about.title}</p>
                  <p className="text-sm text-muted">{about.location}</p>
                </div>
              </div>
              <div className="mt-5 flex max-w-2xl flex-col gap-3 text-ink-soft">
                <p>{about.intro}</p>
                <p>{about.howIWork}</p>
              </div>
              <h3 className="mt-6 font-semibold text-ink">What I bring</h3>
              <ul className="mt-2 flex max-w-2xl list-disc flex-col gap-1.5 pl-5 text-ink-soft">
                {about.whatIBring.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <ul className="mt-4 flex flex-wrap gap-2" aria-label="Skills">
                {about.skills.map((s) => (
                  <li key={s}>
                    <Chip>{s}</Chip>
                  </li>
                ))}
              </ul>
              <h3 className="mt-6 font-semibold text-ink">Other projects</h3>
              <ul className="mt-2 grid gap-4 sm:grid-cols-2">
                {about.projects.map((p) => (
                  <Card as="li" key={p.name}>
                    <h4 className="font-semibold text-ink">{p.name}</h4>
                    <p className="mt-1 text-sm text-ink-soft">{p.line}</p>
                    <p className="mt-3 flex gap-4 text-sm font-semibold">
                      {p.siteUrl && (
                        <a href={p.siteUrl} {...extern} className="text-primary-strong underline">
                          Visit {p.name}
                        </a>
                      )}
                      <a href={p.codeUrl} {...extern} className="text-primary-strong underline">
                        {p.name} code
                      </a>
                    </p>
                  </Card>
                ))}
              </ul>
              <p className="mt-6 max-w-2xl text-ink-soft">
                <strong className="text-ink">Certifications:</strong> {about.certifications}
              </p>
              <p className="mt-2 max-w-2xl text-ink-soft">
                <strong className="text-ink">Looking for:</strong> {about.lookingFor}
              </p>
            </Section>
            <Section id="contact" title="Contact">
              <div className="mb-6 flex flex-wrap gap-3">
                <a href={author.repo} {...extern} className={buttonClass('secondary')}>
                  Code on GitHub <Icon name="external" className="h-4 w-4" />
                </a>
                <a href={author.linkedin} {...extern} className={buttonClass('secondary')}>
                  LinkedIn <Icon name="external" className="h-4 w-4" />
                </a>
                {author.email && (
                  <a href={`mailto:${author.email}`} className={buttonClass('secondary')}>
                    <Icon name="mail" className="h-4 w-4" /> {author.email}
                  </a>
                )}
                {__ABOUT_RESUME__ && (
                  <a href={__ABOUT_RESUME__} download className={buttonClass('secondary')}>
                    <Icon name="download" className="h-4 w-4" /> Download resume
                  </a>
                )}
              </div>
              {featureOn('contactForm') && author.email && <ContactForm />}
            </Section>
          </div>
        </div>
      </div>
    </>
  );
}
