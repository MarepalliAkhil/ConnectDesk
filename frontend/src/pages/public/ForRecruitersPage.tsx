import { useRef, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import about from '@shared/about-me.json';
import { DemoButtons } from '@/components/DemoButtons';
import { Icon } from '@/components/Icon';
import { ArchitectureDiagram, Section, SectionBar, SectionMenu, type Layer } from '@/components/RecruiterSections';
import { Button, buttonClass, Card, Chip, ErrorNote, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { initials } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { assistantName, brand, featureOn } from '@/lib/product';
import { useActiveSection, useScrollToHash } from '@/lib/sectionSpy';

/*
 * "For recruiters": a template page. Rewrite FEATURES, ARCHITECTURE and GUARDRAILS for your product; the
 * About me section comes from shared/about-me.json and the links from "author" in shared/product.json.
 * Keep every claim true of the code: people do check.
 */
const SECTIONS = [
  { id: 'about', label: 'About the product' },
  { id: 'features', label: 'Features' },
  { id: 'architecture', label: 'Architecture' },
  ...(featureOn('assistant') ? [{ id: 'ai', label: 'AI and guardrails' }] : []),
  { id: 'me', label: 'About me' },
  { id: 'contact', label: 'Contact' },
];

const FEATURES = [
  { title: 'Accounts', text: 'Registration, sign-in, invites and password reset. Sessions live in cookies that scripts cannot read.' },
  { title: 'Organisations', text: 'Every record belongs to one organisation, and a query that forgets to say which one fails.' },
  { title: 'Permissions', text: 'One file lists who may do what. Tests check every role against every action, allowed and refused.' },
  { title: 'Audit log', text: 'Sign-ins, role changes, downloads and settings changes are recorded, without personal details.' },
  { title: 'Email', text: 'Messages wait in an outbox and are retried when delivery fails, so nothing is lost.' },
  { title: 'Notifications', text: 'A bell, live toasts and quiet hours that hold what can wait until morning.' },
];

const ARCHITECTURE: Layer[] = [
  {
    title: 'Browser',
    items: ['React 18 and TypeScript', 'Vite and Tailwind', 'Light, dark and reduced motion'],
    link: 'HTTPS, HttpOnly session cookie and CSRF; WebSocket for live updates',
  },
  {
    title: 'API (Django 5.2, REST framework)',
    items: ['Permission file, deny by default', 'Rules in one service per module', 'Audit log', 'AI provider adapter'],
    link: 'Django ORM, always limited to one organisation',
  },
  { title: 'Data and jobs', items: ['PostgreSQL', 'Encrypted personal fields', 'Email outbox', 'Scheduled hooks'] },
];

const GUARDRAILS = [
  'It uses the same permission checks as the pages, with the rights of the person asking.',
  'It can prepare a change but never make one: a card waits for the person to confirm, and the server checks again.',
  'Numbers in an answer are compared with the data the answer was built from. An unsupported number is not shown.',
  'Text inside records is treated as data. A test suite plants instructions there and checks that nothing obeys them.',
  'Daily limits, a monthly budget and a pause after repeated failures. Past any of them, it falls back to simple answers without AI.',
];

const extern = { target: '_blank', rel: 'noreferrer' } as const;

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
      {/* People never see or reach this field; automated senders fill it in. */}
      <div hidden>
        <label>
          Website
          <input tabIndex={-1} autoComplete="off" value={values.website} onChange={(e) => setValues({ ...values, website: e.target.value })} />
        </label>
      </div>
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
        <p className="mt-3 text-lg text-ink-soft">What it does, how it is built, and who built it.</p>
      </header>
      <div className="lg:grid lg:grid-cols-[13rem_1fr] lg:gap-10">
        <SectionMenu sections={SECTIONS} active={active} onPick={pick} />
        <div className="min-w-0">
          <SectionBar sections={SECTIONS} active={active} onPick={pick} />
          <div className="flex flex-col gap-10">
            <Section id="about" title="About the product">
              <p className="max-w-2xl text-ink-soft">{brand.description}</p>
              <div className="mt-6">
                <DemoButtons title="Try it as any role" />
              </div>
            </Section>
            <Section id="features" title="Features">
              <ul className="grid gap-4 sm:grid-cols-2">
                {FEATURES.map((f) => (
                  <Card as="li" key={f.title}>
                    <h3 className="font-semibold text-ink">{f.title}</h3>
                    <p className="mt-1 text-sm text-ink-soft">{f.text}</p>
                  </Card>
                ))}
              </ul>
            </Section>
            <Section id="architecture" title="Architecture">
              <ArchitectureDiagram
                layers={ARCHITECTURE}
                caption="The browser calls one API. Every endpoint checks the permission file before any rule runs."
              />
            </Section>
            {featureOn('assistant') && (
              <Section id="ai" title="AI and guardrails">
                <p className="max-w-2xl text-ink-soft">
                  {assistantName} answers questions about the organisation’s records and prepares changes. It is off until an owner switches it
                  on.
                </p>
                <ul className="mt-4 flex max-w-2xl flex-col gap-3">
                  {GUARDRAILS.map((g) => (
                    <li key={g} className="flex gap-3 text-ink-soft">
                      <Icon name="check" className="mt-0.5 h-5 w-5 shrink-0 text-success" />
                      {g}
                    </li>
                  ))}
                </ul>
              </Section>
            )}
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
