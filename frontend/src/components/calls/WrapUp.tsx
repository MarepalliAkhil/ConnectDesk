import { useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button, CheckboxField, ErrorNote, SelectField, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { clock, refreshCalls, useCounting, type CallDetail, type Phone } from '@/lib/calls';
import { refreshDesk } from '@/lib/live';
import { WrapUpSuggestion } from '../deskai/CallAssist';

/** Counts the wrap-up down; afterwards the next call may come. */
export function WrapUpClock({ phone, since }: { phone: Phone; since: number }) {
  const left = useCounting(phone.wrap_up_left ?? 0, since, -1);
  if (phone.state !== 'wrap_up') return null;
  return <p className="text-sm tabular-nums text-muted">Wrap-up: {clock(left)} until the next call may come.</p>;
}

export function SampleTranscript({ lines }: { lines: CallDetail['sample_transcript'] }) {
  if (!lines.length) return null;
  return (
    <details className="rounded-xl border border-ink/10 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-semibold text-primary-strong">Sample transcript</summary>
      <p className="mt-1 text-xs text-muted">Invented for the demo. Nobody spoke, and nothing was recorded.</p>
      <ul className="mt-2 flex flex-col gap-1.5">
        {lines.map((l, i) => (
          <li key={i} className="text-ink-soft">
            <span className="tabular-nums text-muted">{clock(l.at)}</span>{' '}
            <span className="font-semibold capitalize text-ink">{l.who}:</span> {l.text}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** After a call: what came of it, a note, and a ticket if one is needed. */
export function WrapUpForm({ call, phone, onSaved }: { call: CallDetail; phone: Phone; onSaved: (ticket: SavedTicket) => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ disposition: '', notes: '', contact_name: '', ticket_subject: '' });
  const [ticket, setTicket] = useState(false);
  const save = useMutation({
    mutationFn: () => {
      const { contact_name, ticket_subject, ...rest } = values;
      return api<{ ticket: SavedTicket }>(`/phone/calls/${call.id}/wrap-up`, {
        method: 'POST',
        body: {
          ...rest,
          ...(contact_name.trim() && { contact_name }),
          ...(ticket && { create_ticket: true, ...(ticket_subject.trim() && { ticket_subject }) }),
        },
      });
    },
    onSuccess: (data) => {
      refreshCalls(client);
      refreshDesk(client);
      onSaved(data.ticket);
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = (name: keyof typeof values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <p className="text-sm text-ink-soft">
        <span className="font-semibold text-ink">{call.name || 'New caller'}</span>, {call.result_label.toLowerCase()}
        {call.talk_seconds ? `, ${clock(call.talk_seconds)}` : ''}
      </p>
      {save.isError && !Object.keys(errors).length && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      <WrapUpSuggestion
        call={call.id}
        known={(key) => phone.dispositions.some((d) => d.key === key)}
        onUse={(s) => setValues((v) => ({ ...v, disposition: s.disposition, notes: s.notes }))}
      />
      <SelectField label="Disposition" value={values.disposition} error={errors.disposition} onChange={set('disposition')} required>
        <option value="">What came of it?</option>
        {phone.dispositions.map((d) => (
          <option key={d.key} value={d.key}>
            {d.label}
          </option>
        ))}
      </SelectField>
      <TextAreaField label="Call notes" value={values.notes} error={errors.notes} onChange={set('notes')} className="!min-h-20" />
      {!call.contact && (
        <TextField
          label="Name of the caller"
          hint="Saved as a new contact."
          value={values.contact_name}
          error={errors.contact_name}
          onChange={set('contact_name')}
        />
      )}
      <CheckboxField label="Create ticket from call" checked={ticket} onChange={(e) => setTicket(e.target.checked)} />
      {ticket && (
        <TextField label="Ticket subject" value={values.ticket_subject} error={errors.ticket_subject} onChange={set('ticket_subject')} />
      )}
      <SampleTranscript lines={call.sample_transcript} />
      <Button type="submit" disabled={save.isPending || !values.disposition}>
        {save.isPending ? 'Saving…' : 'Save and finish'}
      </Button>
    </form>
  );
}

export type SavedTicket = { id: string; number: string } | null;

export function SavedNote({ ticket }: { ticket: SavedTicket }) {
  return (
    <SuccessNote>
      Call saved.{' '}
      {ticket && (
        <Link to={`/tickets/${ticket.id}`} className="font-semibold underline">
          Open {ticket.number}
        </Link>
      )}
    </SuccessNote>
  );
}
