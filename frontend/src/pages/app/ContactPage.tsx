import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { CallButton } from '@/components/calls/CallButton';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { ContactDialog, LogCallDialog, NewTicketDialog } from '@/components/DeskForms';
import { Icon, type AnyIcon } from '@/components/Icon';
import { Button, Card, Chip, ErrorNote, PageHeader, PageLoader, TextAreaField } from '@/components/ui';
import { api, problemText } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { refreshDesk } from '@/lib/live';
import { can } from '@/lib/policy';
import type { Contact, ContactDetail, TimelineEntry } from '@/lib/types';

const ICONS: Record<TimelineEntry['kind'], AnyIcon> = { conversation: 'chat', ticket: 'clipboard', call: 'phone', note: 'edit' };
const KINDS: Record<TimelineEntry['kind'], string> = { conversation: 'Conversation', ticket: 'Ticket', call: 'Call', note: 'Note' };

function Timeline({ entries }: { entries: TimelineEntry[] }) {
  if (!entries.length) return <p className="mt-3 text-sm text-muted">Nothing yet. Conversations, tickets, calls and notes appear here.</p>;
  return (
    <ol className="mt-4 flex flex-col gap-4 border-l-2 border-ink/10 pl-5">
      {entries.map((e) => (
        <li key={`${e.kind}-${e.id}`} className="relative">
          <span
            aria-hidden="true"
            className="absolute -left-[2.1rem] top-0 flex h-6 w-6 items-center justify-center rounded-full bg-primary-soft text-primary-strong"
          >
            <Icon name={ICONS[e.kind]} className="h-3.5 w-3.5" />
          </span>
          <p className="text-sm">
            <span className="sr-only">{KINDS[e.kind]}: </span>
            {e.link ? (
              <Link to={e.link} className="break-words font-semibold text-primary-strong underline">
                {e.title}
              </Link>
            ) : (
              <span className="font-semibold text-ink">{e.title}</span>
            )}
            <time dateTime={e.at} className="block text-xs text-muted">
              {formatTime(e.at)}
            </time>
          </p>
          {e.text && <p className="mt-0.5 whitespace-pre-line break-words text-sm text-ink-soft">{e.text}</p>}
        </li>
      ))}
    </ol>
  );
}

function NoteForm({ id }: { id: string }) {
  const client = useQueryClient();
  const [body, setBody] = useState('');
  const save = useMutation({
    mutationFn: () => api(`/contacts/${id}/notes`, { method: 'POST', body: { body } }),
    onSuccess: () => {
      setBody('');
      refreshDesk(client);
    },
  });
  return (
    <form
      noValidate
      className="mt-3 flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (body.trim()) save.mutate();
      }}
    >
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      <TextAreaField label="New note" hint="Only your team sees it." value={body} onChange={(e) => setBody(e.target.value)} />
      <Button type="submit" variant="secondary" className="self-start" disabled={save.isPending || !body.trim()}>
        Add note
      </Button>
    </form>
  );
}

export function ContactPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<'edit' | 'ticket' | 'call' | null>(null);
  const [other, setOther] = useState<Contact | null>(null);
  const contact = useQuery({ queryKey: ['contact', id], queryFn: () => api<ContactDetail>(`/contacts/${id}`) });
  const merge = useMutation({
    mutationFn: (otherId: string) => api(`/contacts/${id}/merge`, { method: 'POST', body: { other: otherId } }),
    onSuccess: () => {
      setOther(null);
      void client.invalidateQueries({ queryKey: ['contacts'] });
      refreshDesk(client);
    },
  });
  const c = contact.data;
  useDocumentTitle(c?.name);
  if (contact.isPending) return <PageLoader />;
  if (!c) return <ErrorNote onRetry={() => void contact.refetch()}>We could not open this contact.</ErrorNote>;
  const may = (action: string) => can(user!.role, action);
  const facts: [string, string | undefined][] = [
    ['Email', c.email],
    ['Phone', c.phone],
    ['Company', c.company?.name],
    ['Language', c.language],
    ['Owner', c.owner?.name],
  ];
  return (
    <>
      <Link to="/contacts" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Contacts
      </Link>
      <PageHeader
        title={c.name}
        actions={
          <>
            {c.phone && <CallButton target={{ contact: c.id }} name={c.name} />}
            {may('tickets.create') && <Button onClick={() => setDialog('ticket')}>New ticket</Button>}
            {may('calls.log') && (
              <Button variant="secondary" onClick={() => setDialog('call')}>
                Log a call
              </Button>
            )}
            {may('contacts.update') && (
              <Button variant="secondary" onClick={() => setDialog('edit')}>
                Edit
              </Button>
            )}
          </>
        }
      />
      {c.duplicates.length > 0 && (
        <div className="mb-5 rounded-xl border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning">
          <p className="font-semibold">This may be the same person:</p>
          <ul className="mt-1 flex flex-col gap-1">
            {c.duplicates.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Link to={`/contacts/${d.id}`} className="font-semibold underline">
                  {d.name}
                </Link>
                <span className="break-all">{[d.email, d.phone].filter(Boolean).join(', ')}</span>
                {may('contacts.merge') && (
                  <Button variant="secondary" aria-label={`Merge ${d.name} into ${c.name}`} onClick={() => setOther(d)}>
                    Merge
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Details</h2>
          <dl className="mt-3 flex flex-col gap-3 text-sm">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted">{label}</dt>
                <dd className="break-words font-medium text-ink">{value || 'Not known'}</dd>
              </div>
            ))}
          </dl>
          {c.tags.length > 0 && (
            <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="Tags">
              {c.tags.map((t) => (
                <li key={t}>
                  <Chip>{t}</Chip>
                </li>
              ))}
            </ul>
          )}
          {c.notes && <p className="mt-4 whitespace-pre-line break-words text-sm text-ink-soft">{c.notes}</p>}
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">History</h2>
          {may('contacts.note') && <NoteForm id={c.id} />}
          <Timeline entries={c.timeline} />
        </Card>
      </div>
      {dialog === 'edit' && <ContactDialog contact={c} onClose={() => setDialog(null)} onDone={() => setDialog(null)} />}
      {dialog === 'call' && <LogCallDialog contact={c} onClose={() => setDialog(null)} />}
      {dialog === 'ticket' && <NewTicketDialog contact={c} onClose={() => setDialog(null)} onDone={(t) => navigate(`/tickets/${t.id}`)} />}
      {other && (
        <ConfirmDialog
          title={`Merge ${other.name} into ${c.name}?`}
          okLabel="Merge contacts"
          busy={merge.isPending}
          error={merge.isError ? problemText(merge.error) : undefined}
          onConfirm={() => merge.mutate(other.id)}
          onCancel={() => {
            merge.reset();
            setOther(null);
          }}
        >
          Conversations, tickets, calls and notes move here, blanks are filled in, and the record of {other.name} is deleted. This cannot be
          undone.
        </ConfirmDialog>
      )}
    </>
  );
}
