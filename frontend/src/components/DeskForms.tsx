import { useDeferredValue, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, errorText, qs } from '@/lib/api';
import { assignableIn, CALL_OUTCOMES, PRIORITIES, TICKET_TYPES, splitTags, useCompanies, useTeams } from '@/lib/desk';
import { refreshDesk } from '@/lib/live';
import type { Contact, Paginated, Ref, TicketDetail } from '@/lib/types';
import { Dialog } from './Dialog';
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from './ui';

const fieldErrors = (error: unknown) => (error instanceof ApiError ? error.fieldErrors : {});

function Actions({ busy, label, onClose }: { busy: boolean; label: string; onClose: () => void }) {
  return (
    <div className="flex gap-2">
      <Button type="submit" disabled={busy}>
        {busy ? 'Saving…' : label}
      </Button>
      <Button variant="ghost" onClick={onClose}>
        Cancel
      </Button>
    </div>
  );
}

function DeskForm({
  title,
  description,
  error,
  busy,
  label,
  onSubmit,
  onClose,
  children,
}: {
  title: string;
  description?: string;
  error: unknown;
  busy: boolean;
  label: string;
  onSubmit: () => void;
  onClose: () => void;
  children: React.ReactNode;
}) {
  return (
    <Dialog title={title} description={description} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          onSubmit();
        }}
      >
        {Boolean(error) && <ErrorNote>{errorText(error)}</ErrorNote>}
        {children}
        <Actions busy={busy} label={label} onClose={onClose} />
      </form>
    </Dialog>
  );
}

/** Find a customer by part of the name, or the whole email address or number. */
function ContactPicker({ value, onChange, error }: { value: Ref | null; onChange: (c: Ref | null) => void; error?: string }) {
  const [text, setText] = useState('');
  const q = useDeferredValue(text.trim());
  const found = useQuery({
    queryKey: ['contacts', 'pick', q],
    queryFn: () => api<Paginated<Contact>>(`/contacts${qs({ q, page_size: 8 })}`),
    enabled: !value && q.length >= 2,
  });
  if (value) {
    return (
      <p className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-ink/15 px-4 py-2 text-sm text-ink">
        <span>
          Customer: <strong>{value.name}</strong>
        </span>
        <Button variant="ghost" onClick={() => onChange(null)}>
          Change
        </Button>
      </p>
    );
  }
  return (
    <div>
      <TextField
        label="Find the customer"
        type="search"
        hint="Part of the name, or the whole email address or number."
        value={text}
        error={error}
        data-autofocus
        onChange={(e) => setText(e.target.value)}
      />
      {found.data && (
        <ul className="mt-2 flex flex-col gap-1" aria-label="Customers found">
          {found.data.results.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className="flex min-h-11 w-full flex-col items-start justify-center rounded-xl px-3 text-left text-sm hover:bg-primary-soft"
                onClick={() => onChange({ id: c.id, name: c.name })}
              >
                <span className="font-semibold text-ink">{c.name}</span>
                <span className="text-xs text-muted">{c.company?.name ?? c.email}</span>
              </button>
            </li>
          ))}
          {!found.data.results.length && <li className="px-3 py-2 text-sm text-muted">Nobody found. Add them under Contacts first.</li>}
        </ul>
      )}
    </div>
  );
}

/** A ticket of a conversation (then only the details are asked), or a new one for a customer. */
export function NewTicketDialog({
  conversation,
  contact,
  onClose,
  onDone,
}: {
  conversation?: { id: string; subject: string; team: Ref; priority: string };
  contact?: Ref;
  onClose: () => void;
  onDone: (ticket: TicketDetail) => void;
}) {
  const client = useQueryClient();
  const teams = useTeams();
  const [who, setWho] = useState<Ref | null>(contact ?? null);
  const [values, setValues] = useState({
    subject: conversation?.subject ?? '',
    priority: conversation?.priority ?? 'normal',
    type: 'question',
    team: conversation?.team.id ?? '',
    assignee: '',
    message: '',
  });
  const save = useMutation({
    mutationFn: () => {
      const { team, assignee, message, ...rest } = values;
      const body = { ...rest, ...(team && { team }), ...(assignee && { assignee }), ...(message && { message }) };
      const about = conversation ? { conversation: conversation.id } : { contact: who?.id };
      return api<TicketDetail>('/tickets', { method: 'POST', body: { ...body, ...about } });
    },
    onSuccess: (ticket) => {
      refreshDesk(client);
      onDone(ticket);
    },
  });
  const errors = fieldErrors(save.error);
  const set = (name: keyof typeof values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
  const team = values.team || teams.data?.results[0]?.id || '';
  return (
    <DeskForm
      title="New ticket"
      error={save.error}
      busy={save.isPending}
      label="Create ticket"
      onSubmit={() => save.mutate()}
      onClose={onClose}
    >
      {!conversation && !contact && <ContactPicker value={who} onChange={setWho} error={errors.contact} />}
      <TextField label="Subject" value={values.subject} error={errors.subject} maxLength={200} onChange={set('subject')} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField label="Priority" value={values.priority} onChange={set('priority')}>
          {Object.entries(PRIORITIES).map(([key, p]) => (
            <option key={key} value={key}>
              {p.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Type" value={values.type} onChange={set('type')}>
          {Object.entries(TICKET_TYPES).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Team"
          value={team}
          error={errors.team}
          onChange={(e) => setValues({ ...values, team: e.target.value, assignee: '' })}
        >
          {teams.data?.results.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Assignee" value={values.assignee} error={errors.assignee} onChange={set('assignee')}>
          <option value="">By the team’s rule</option>
          {assignableIn(teams.data, team).map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </SelectField>
      </div>
      {!conversation && (
        <TextAreaField
          label="What it is about"
          hint="Saved as an internal note. Nothing is sent to the customer."
          value={values.message}
          onChange={set('message')}
        />
      )}
    </DeskForm>
  );
}

export function LogCallDialog({ contact, onClose }: { contact?: Contact; onClose: () => void }) {
  const client = useQueryClient();
  const [who, setWho] = useState<Ref | null>(contact ?? null);
  const [values, setValues] = useState({
    direction: 'incoming',
    number: contact?.phone_masked ? '' : (contact?.phone ?? ''),
    minutes: '',
    seconds: '',
    outcome: 'answered',
    notes: '',
  });
  const save = useMutation({
    mutationFn: () => {
      const { minutes, seconds, number, ...rest } = values;
      const duration_seconds = (Number(minutes) || 0) * 60 + (Number(seconds) || 0);
      return api('/calls', { method: 'POST', body: { ...rest, contact: who?.id, duration_seconds, ...(number && { number }) } });
    },
    onSuccess: () => {
      refreshDesk(client);
      onClose();
    },
  });
  const errors = fieldErrors(save.error);
  const set = (name: keyof typeof values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
  return (
    <DeskForm
      title="Log a call"
      description="For a call you already made or took. This does not dial."
      error={save.error}
      busy={save.isPending}
      label="Save call"
      onSubmit={() => save.mutate()}
      onClose={onClose}
    >
      {!contact && <ContactPicker value={who} onChange={setWho} error={errors.contact} />}
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField label="Direction" value={values.direction} onChange={set('direction')}>
          <option value="incoming">Incoming</option>
          <option value="outgoing">Outgoing</option>
        </SelectField>
        <SelectField label="Outcome" value={values.outcome} onChange={set('outcome')}>
          {Object.entries(CALL_OUTCOMES).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextField label="Minutes" type="number" min={0} value={values.minutes} onChange={set('minutes')} />
        <TextField label="Seconds" type="number" min={0} max={59} value={values.seconds} onChange={set('seconds')} />
      </div>
      <TextField
        label="Number"
        type="tel"
        hint="Empty: the contact’s own number."
        value={values.number}
        error={errors.number}
        onChange={set('number')}
      />
      <TextAreaField label="Notes" value={values.notes} onChange={set('notes')} />
    </DeskForm>
  );
}

/** Stands in for a mail server, so the inbox can be tried without one. */
export function ReceiveEmailDialog({ onClose, onDone }: { onClose: () => void; onDone: (conversation: string) => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ from_email: '', from_name: '', subject: '', body: '' });
  const send = useMutation({
    mutationFn: () => api<{ conversation: string }>('/inbox/receive-email', { method: 'POST', body: values }),
    onSuccess: (data) => {
      refreshDesk(client);
      onDone(data.conversation);
    },
  });
  const errors = fieldErrors(send.error);
  const field = (name: keyof typeof values) => ({
    value: values[name],
    error: errors[name],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <DeskForm
      title="Simulate an incoming email"
      description="Write as a customer would. To continue a conversation, use the subject of the email they received, with its [ref:…]."
      error={send.error}
      busy={send.isPending}
      label="Receive email"
      onSubmit={() => send.mutate()}
      onClose={onClose}
    >
      <TextField label="From (email)" type="email" data-autofocus required {...field('from_email')} />
      <TextField label="From (name)" {...field('from_name')} />
      <TextField label="Subject" {...field('subject')} />
      <TextAreaField label="Text" required {...field('body')} />
    </DeskForm>
  );
}

export function ContactDialog({
  contact,
  onClose,
  onDone,
}: {
  contact?: Contact;
  onClose: () => void;
  onDone: (contact: Contact) => void;
}) {
  const client = useQueryClient();
  const teams = useTeams();
  const companies = useCompanies();
  const [values, setValues] = useState({
    name: contact?.name ?? '',
    email: contact?.email ?? '',
    phone: contact?.phone_masked ? '' : (contact?.phone ?? ''),
    company: contact?.company?.id ?? '',
    owner: contact?.owner?.id ?? '',
    language: contact?.language ?? '',
    tags: contact?.tags.join(', ') ?? '',
    notes: contact?.notes ?? '',
  });
  const save = useMutation({
    mutationFn: () => {
      const { phone, ...rest } = values;
      const body = {
        ...rest,
        company: values.company || null,
        owner: values.owner || null,
        tags: splitTags(values.tags),
        // A masked number is not sent back: an empty box leaves it as it is.
        ...((phone || !contact?.phone_masked) && { phone }),
      };
      return contact
        ? api<Contact>(`/contacts/${contact.id}`, { method: 'PATCH', body })
        : api<Contact>('/contacts', { method: 'POST', body });
    },
    onSuccess: (saved) => {
      void client.invalidateQueries({ queryKey: ['contacts'] });
      refreshDesk(client);
      onDone(saved);
    },
  });
  const errors = fieldErrors(save.error);
  const field = (name: keyof typeof values) => ({
    value: values[name],
    error: errors[name],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <DeskForm
      title={contact ? 'Edit contact' : 'New contact'}
      error={save.error}
      busy={save.isPending}
      label="Save contact"
      onSubmit={() => save.mutate()}
      onClose={onClose}
    >
      <TextField label="Name" data-autofocus required {...field('name')} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Email" type="email" {...field('email')} />
        <TextField
          label="Phone"
          type="tel"
          hint={contact?.phone_masked ? `Now ${contact.phone}. Empty: stays as it is.` : undefined}
          {...field('phone')}
        />
        <SelectField label="Company" {...field('company')}>
          <option value="">None</option>
          {companies.data?.results.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Owner" {...field('owner')}>
          <option value="">Nobody</option>
          {teams.data?.people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </SelectField>
        <TextField label="Language" {...field('language')} />
        <TextField label="Tags" hint="Separate them with commas." {...field('tags')} />
      </div>
      <TextAreaField label="About this customer" {...field('notes')} />
    </DeskForm>
  );
}
