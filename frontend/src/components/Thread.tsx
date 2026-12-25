import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, problemText } from '@/lib/api';
import { CHANNELS, useCanned } from '@/lib/desk';
import { onInsert } from '@/lib/deskai';
import { formatTime } from '@/lib/format';
import { refreshDesk } from '@/lib/live';
import type { CallLog, ConversationDetail, Message } from '@/lib/types';
import { Icon } from './Icon';
import { Button, ErrorNote, SelectField, TextAreaField } from './ui';

const BUBBLE: Record<Message['kind'], string> = {
  incoming: 'mr-6 border-ink/15 bg-canvas sm:mr-16',
  outgoing: 'ml-6 border-primary/30 bg-primary-soft sm:ml-16',
  note: 'mx-3 border-dashed border-warning/50 bg-warning-soft sm:mx-8',
};

function CallLine({ call }: { call: CallLog }) {
  return (
    <li className="glass-subtle flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl px-4 py-3 text-sm text-ink-soft">
      <Icon name="phone" className="h-4 w-4 shrink-0 text-primary-strong" />
      <span className="font-semibold text-ink">
        {call.direction === 'incoming' ? 'Incoming' : 'Outgoing'} call: {call.outcome_label}
      </span>
      <span>
        {Math.floor(call.duration_seconds / 60)} min {call.duration_seconds % 60} s
      </span>
      {call.number && <span>{call.number}</span>}
      <span className="text-muted">
        {call.agent ?? 'Someone who left'}, {formatTime(call.started_at)}
      </span>
    </li>
  );
}

/** The messages of a conversation, oldest first. Internal notes look different and say so in words. */
export function Messages({ conversation }: { conversation: ConversationDetail }) {
  const box = useRef<HTMLDivElement>(null);
  const count = conversation.messages.length;
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [count]);
  return (
    <div
      ref={box}
      role="log"
      aria-label="Messages"
      tabIndex={0}
      className="relative max-h-[34rem] overflow-y-auto rounded-xl border border-ink/10 bg-surface/60 p-3 sm:p-4"
    >
      <ul className="flex flex-col gap-3">
        {conversation.calls.map((call) => (
          <CallLine key={call.id} call={call} />
        ))}
        {conversation.messages.map((m) => (
          <li key={m.id} className={`rounded-xl border px-4 py-3 ${BUBBLE[m.kind]}`}>
            <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-xs text-ink-soft">
              <span className="font-semibold text-ink">
                {m.kind === 'incoming' ? conversation.contact.name : (m.author ?? 'Someone who left')}
                {m.kind === 'note' && <span className="font-semibold text-warning"> · Internal note, only your team sees it</span>}
              </span>
              <time dateTime={m.created_at}>{formatTime(m.created_at)}</time>
            </p>
            <p className="mt-1 whitespace-pre-line break-words text-sm text-ink">{m.body}</p>
          </li>
        ))}
      </ul>
      {!count && !conversation.calls.length && <p className="text-sm text-muted">Nothing written yet.</p>}
    </div>
  );
}

/** Answer the customer or write an internal note. `base` is the API path of the conversation or the ticket. */
export function Composer({ base, conversation }: { base: string; conversation: ConversationDetail }) {
  const client = useQueryClient();
  const name = useId();
  const [mode, setMode] = useState<'reply' | 'notes'>('reply');
  const [body, setBody] = useState('');
  const [hint, setHint] = useState('');
  const canned = useCanned();
  const send = useMutation({
    mutationFn: () => api(`${base}/${mode}`, { method: 'POST', body: { body } }),
    onSuccess: () => {
      setBody('');
      setHint('');
      refreshDesk(client);
    },
  });
  const insert = useMutation({
    mutationFn: (id: string) => api<{ text: string; empty: string[] }>(`/canned/${id}?conversation=${conversation.id}`),
    onSuccess: ({ text, empty }) => {
      setBody((before) => (before.trim() ? `${before.trimEnd()}\n\n${text}` : text));
      setHint(empty.length ? `Nothing to fill in for ${empty.join(', ')}. Check the text before you send it.` : '');
    },
  });
  // A Desk AI reply the person chose: it only fills the box; sending stays theirs.
  useEffect(
    () =>
      onInsert(conversation.id, (text) => {
        setMode('reply');
        setBody((before) => (before.trim() ? `${before.trimEnd()}\n\n${text}` : text));
        setHint('Suggested by Desk AI. Read it, fill in any [confirm …], then send it yourself.');
      }),
    [conversation.id],
  );
  const byEmail = conversation.channel !== 'chat';
  const noAddress = mode === 'reply' && byEmail && !conversation.contact.email;
  const error = send.error ?? insert.error;
  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (body.trim()) send.mutate();
      }}
    >
      <fieldset>
        <legend className="sr-only">What to write</legend>
        <div className="inline-flex rounded-xl border border-ink/15 bg-canvas p-1">
          {(['reply', 'notes'] as const).map((key) => (
            <label
              key={key}
              className={`flex min-h-10 cursor-pointer items-center rounded-lg px-4 text-sm font-semibold has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary ${
                mode === key ? 'bg-surface text-ink shadow-card' : 'text-ink-soft'
              }`}
            >
              <input type="radio" name={name} className="sr-only" checked={mode === key} onChange={() => setMode(key)} />
              {key === 'reply' ? 'Reply' : 'Internal note'}
            </label>
          ))}
        </div>
      </fieldset>
      {error && <ErrorNote>{problemText(error)}</ErrorNote>}
      {mode === 'reply' && Boolean(canned.data?.results.length) && (
        <SelectField label="Insert a canned response" value="" onChange={(e) => e.target.value && insert.mutate(e.target.value)}>
          <option value="">Choose…</option>
          {canned.data?.results.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
            </option>
          ))}
        </SelectField>
      )}
      <TextAreaField
        label={mode === 'reply' ? 'Your answer' : 'Note for your team'}
        hint={
          hint ||
          (mode === 'notes'
            ? 'The customer never sees this.'
            : byEmail
              ? 'Goes to the customer by email.'
              : `Appears in the customer's ${CHANNELS.chat.label.toLowerCase()} at once.`)
        }
        value={body}
        maxLength={10_000}
        onChange={(e) => setBody(e.target.value)}
      />
      {noAddress && <p className="text-sm text-warning">This customer has no email address. Call them and log the call.</p>}
      <Button type="submit" className="self-start" disabled={send.isPending || !body.trim() || noAddress}>
        <Icon name="send" className="h-4 w-4" />
        {send.isPending ? 'Saving…' : mode === 'reply' ? 'Send answer' : 'Save note'}
      </Button>
    </form>
  );
}
