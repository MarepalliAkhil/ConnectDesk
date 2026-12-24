import { Link } from 'react-router-dom';
import { buttonClass } from '@/components/ui';
import { useDocumentTitle, useNoIndex } from '@/lib/hooks';

export function NotFoundPage() {
  useDocumentTitle('Page not found');
  useNoIndex();
  return (
    <div className="mx-auto max-w-md py-12 text-center">
      <h1 className="font-display text-3xl font-semibold text-ink">Page not found</h1>
      <p className="mt-3 text-ink-soft">The address may be mistyped, or the page may have moved.</p>
      <Link to="/" className={buttonClass('primary', 'mt-6')}>
        Go to the home page
      </Link>
    </div>
  );
}
