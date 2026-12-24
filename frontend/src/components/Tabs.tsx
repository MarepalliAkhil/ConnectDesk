import { Link } from 'react-router-dom';

/** Two or more views of one page, each with its own address. */
export function LinkTabs({ label, tabs }: { label: string; tabs: { to: string; label: string; on: boolean }[] }) {
  return (
    <nav aria-label={label} className="mb-4 flex flex-wrap gap-2">
      {tabs.map((t) => (
        <Link
          key={t.to}
          to={t.to}
          aria-current={t.on ? 'page' : undefined}
          className={`press inline-flex min-h-10 items-center rounded-full border px-4 text-sm font-semibold ${
            t.on ? 'border-primary bg-primary-soft text-primary-strong' : 'glass-pill text-ink-soft'
          }`}
        >
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
