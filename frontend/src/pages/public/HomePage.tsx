import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { DemoButtons } from '@/components/DemoButtons';
import { buttonClass, Card } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { brand, featureOn } from '@/lib/product';

/** The front page. Its words come from shared/product.json: tagline, description and highlights. */
export function HomePage() {
  useDocumentTitle(`${brand.name} · ${brand.tagline}`, true);
  const { user } = useAuth();
  return (
    <div className="flex flex-col gap-12 lg:gap-16">
      <section className="max-w-3xl pt-6 lg:pt-14">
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
      </section>
      <ul className="grid gap-4 md:grid-cols-3">
        {brand.highlights.map((h) => (
          <Card as="li" key={h.title}>
            <h2 className="font-display text-lg font-semibold text-ink">{h.title}</h2>
            <p className="mt-2 text-ink-soft">{h.text}</p>
          </Card>
        ))}
      </ul>
      {!user && <DemoButtons />}
    </div>
  );
}
