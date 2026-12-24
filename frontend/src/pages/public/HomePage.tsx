import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { DemoButtons } from '@/components/DemoButtons';
import { Icon, type AnyIcon } from '@/components/Icon';
import { Badge, buttonClass, Card, type Tone } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { brand, featureOn } from '@/lib/product';

const PREVIEW: { icon: AnyIcon; name: string; text: string; badge: string; tone: Tone }[] = [
  { icon: 'chat', name: 'Kavya Reddy', text: 'The router light is red since morning', badge: 'Waiting', tone: 'info' },
  { icon: 'mail', name: 'Lakeview Dental', text: 'Re: Invoice with our tax number', badge: '3 h 20 min left', tone: 'neutral' },
  { icon: 'clipboard', name: 'Arjun Pillai', text: 'Technician did not come', badge: 'Breaching soon', tone: 'warning' },
  { icon: 'phone', name: 'Tamarind Cafes', text: 'Call back about the second branch', badge: 'Sales', tone: 'success' },
];

const FEATURES: { icon: AnyIcon; title: string; text: string }[] = [
  { icon: 'chat', title: 'Web chat', text: 'Put the chat on your own website. Your team answers live from the inbox.' },
  { icon: 'clock', title: 'Targets in business hours', text: 'Nights, weekends and holidays do not count, and neither does waiting for the customer.' },
  { icon: 'users', title: 'Work shared out in turn', text: 'New tickets go to the next available person. Away means away.' },
  { icon: 'edit', title: 'Ready answers', text: 'Canned responses fill in the customer’s name and the ticket number.' },
  { icon: 'shield', title: 'Notes that stay inside', text: 'Write to your colleagues next to the conversation. Customers never see it.' },
  { icon: 'chart', title: 'A view for supervisors', text: 'Open work by team, targets kept today, answer times and who is online.' },
];

/** The front page. Tagline, description and highlights come from shared/product.json. */
export function HomePage() {
  useDocumentTitle(`${brand.name} · ${brand.tagline}`, true);
  const { user } = useAuth();
  return (
    <div className="flex flex-col gap-14 lg:gap-20">
      <section className="grid items-center gap-10 pt-6 lg:grid-cols-[1.15fr_1fr] lg:pt-12">
        <div className="min-w-0">
          <h1 className="font-display text-4xl font-bold tracking-tight text-ink sm:text-5xl lg:text-6xl">{brand.tagline}</h1>
          <p className="mt-5 max-w-2xl text-lg leading-8 text-ink-soft">{brand.description}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            {user ? (
              <Link to={user.dashboard} className={buttonClass('primary', 'min-h-12 px-6 text-base')}>
                Open your dashboard
              </Link>
            ) : (
              <>
                {featureOn('registration') && (
                  <Link to="/register" className={buttonClass('primary', 'min-h-12 px-6 text-base')}>
                    Create account
                  </Link>
                )}
                <Link to="/login" className={buttonClass('secondary', 'min-h-12 px-6 text-base')}>
                  Sign in
                </Link>
              </>
            )}
          </div>
        </div>
        {/* A drawing of the inbox, for the eye only: the text around it says the same. */}
        <div aria-hidden="true" className="glass min-w-0 rounded-xl2 p-4 shadow-lift">
          <p className="mb-3 flex items-center justify-between text-sm font-semibold text-ink">
            Inbox <span className="text-xs font-normal text-muted">All channels</span>
          </p>
          <ul className="flex flex-col gap-2">
            {PREVIEW.map((row) => (
              <li key={row.name} className="flex items-center gap-3 rounded-xl border border-ink/10 bg-surface px-3 py-2.5">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary-strong">
                  <Icon name={row.icon} className="h-4 w-4" />
                </span>
                <span className="min-w-0 flex-1 text-sm">
                  <span className="block truncate font-semibold text-ink">{row.name}</span>
                  <span className="block truncate text-ink-soft">{row.text}</span>
                </span>
                <Badge tone={row.tone}>{row.badge}</Badge>
              </li>
            ))}
          </ul>
        </div>
      </section>
      {!user && <DemoButtons />}
      <ul className="grid gap-4 md:grid-cols-3">
        {brand.highlights.map((h) => (
          <Card as="li" key={h.title}>
            <h2 className="font-display text-lg font-semibold text-ink">{h.title}</h2>
            <p className="mt-2 text-ink-soft">{h.text}</p>
          </Card>
        ))}
      </ul>
      <section aria-labelledby="features-heading">
        <h2 id="features-heading" className="font-display text-2xl font-semibold text-ink sm:text-3xl">
          What your team gets
        </h2>
        <ul className="mt-6 grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <li key={f.title} className="flex gap-3">
              <Icon name={f.icon} className="mt-0.5 h-5 w-5 shrink-0 text-primary-strong" />
              <div>
                <h3 className="font-semibold text-ink">{f.title}</h3>
                <p className="mt-1 text-sm text-ink-soft">{f.text}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="customer-heading" className="glass rounded-xl2 p-6 sm:p-8">
        <h2 id="customer-heading" className="font-display text-2xl font-semibold text-ink">
          See it as a customer
        </h2>
        <p className="mt-2 max-w-2xl text-ink-soft">
          Write to the demo business, then sign in as a support agent and answer yourself. The businesses are fictional, and calls are
          simulated: nothing here dials a real number.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <Link to="/widget" className={buttonClass('secondary')}>
            <Icon name="chat" className="h-4 w-4" /> Open the chat
          </Link>
          <Link to="/contact" className={buttonClass('secondary')}>
            <Icon name="mail" className="h-4 w-4" /> Contact form
          </Link>
        </div>
      </section>
    </div>
  );
}
