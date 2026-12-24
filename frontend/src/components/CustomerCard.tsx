import { Link } from 'react-router-dom';
import type { ConversationDetail } from '@/lib/types';
import { CallButton } from './calls/CallButton';
import { Chip } from './ui';

/** Who the conversation is with. */
export function CustomerCard({ c }: { c: ConversationDetail }) {
  const typed = c.channel === 'chat' || c.channel === 'form';
  return (
    <div className="text-sm">
      <h2 className="font-display text-lg font-semibold text-ink">Customer</h2>
      <Link to={`/contacts/${c.contact.id}`} className="mt-2 inline-block font-semibold text-primary-strong underline">
        {c.contact.name}
      </Link>
      <ul className="mt-1 flex flex-col gap-0.5 text-ink-soft">
        {c.contact.company && <li>{c.contact.company.name}</li>}
        {c.contact.email && <li className="break-all">{c.contact.email}</li>}
        {c.contact.phone && <li>{c.contact.phone}</li>}
        {c.contact.language && <li>Speaks {c.contact.language}</li>}
      </ul>
      {c.contact.phone && (
        <div className="mt-3">
          <CallButton target={{ contact: c.contact.id }} name={c.contact.name} />
        </div>
      )}
      {c.contact.tags.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Contact tags">
          {c.contact.tags.map((t) => (
            <li key={t}>
              <Chip>{t}</Chip>
            </li>
          ))}
        </ul>
      )}
      {typed && (
        <p className="mt-3 rounded-lg bg-warning-soft px-3 py-2 text-xs text-warning">
          The visitor typed this email address and nobody has checked it. Do not share account details on it alone.
        </p>
      )}
    </div>
  );
}
