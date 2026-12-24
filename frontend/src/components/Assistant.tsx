import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { streamChat, type AiEvent, type AiProposal, type AiStatus, type BasicReply } from '@/lib/ai';
import { api, errorText } from '@/lib/api';
import { assistantName } from '@/lib/product';
import { Icon } from './Icon';
import { Badge, Button, ErrorNote } from './ui';

interface Turn {
  id: number;
  question: string;
  answer: string;
  links?: BasicReply['links'];
  proposals: AiProposal[];
  error?: string;
  busy: boolean;
}

const STATUS: Record<AiProposal['status'], string> = {
  pending: 'Waiting for you',
  done: 'Done',
  cancelled: 'Cancelled',
  expired: 'Expired',
  failed: 'Did not work',
};

/** A change the assistant prepared. Nothing happens until the person confirms; the server then checks
 * their permission again. */
export function ProposalCard({ proposal: initial }: { proposal: AiProposal }) {
  const client = useQueryClient();
  const [proposal, setProposal] = useState(initial);
  const decide = useMutation({
    mutationFn: (what: 'confirm' | 'cancel') => api<AiProposal>(`/ai/proposals/${proposal.id}/${what}`, { method: 'POST' }),
    onSuccess: (next) => {
      setProposal(next);
      if (next.status === 'done') void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
    },
  });
  return (
    <div className="rounded-xl border border-primary/40 bg-surface p-3" role="group" aria-label="Proposed change">
      <Badge tone={proposal.status === 'done' ? 'success' : proposal.status === 'pending' ? 'info' : 'neutral'}>
        {STATUS[proposal.status]}
      </Badge>
      <p className="mt-2 whitespace-pre-line break-words text-sm text-ink">{proposal.result?.summary || proposal.summary}</p>
      {decide.isError && (
        <div className="mt-2">
          <ErrorNote>{errorText(decide.error)}</ErrorNote>
        </div>
      )}
      {proposal.status === 'pending' && (
        <div className="mt-3 flex gap-2">
          <Button onClick={() => decide.mutate('confirm')} disabled={decide.isPending}>
            Confirm
          </Button>
          <Button variant="ghost" onClick={() => decide.mutate('cancel')} disabled={decide.isPending}>
            Cancel
          </Button>
        </div>
      )}
    </div>
  );
}

function Consent({ notice, onDone }: { notice: string; onDone: () => void }) {
  const accept = useMutation({ mutationFn: () => api('/ai/consent', { method: 'POST' }), onSuccess: onDone });
  return (
    <div className="flex flex-col gap-3">
      <p className="font-semibold text-ink">Before you start</p>
      <p className="text-sm text-ink-soft">{notice} You can withdraw this any time in your profile.</p>
      {accept.isError && <ErrorNote>{errorText(accept.error)}</ErrorNote>}
      <Button className="self-start" onClick={() => accept.mutate()} disabled={accept.isPending}>
        I understand, continue
      </Button>
    </div>
  );
}

/** The assistant: a button in the corner and a chat panel. It answers with the AI service when that is on
 * and accepted, and with the pages that match the question otherwise. */
export function Assistant() {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const next = useRef(1);
  const input = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const status = useQuery({ queryKey: ['ai-status'], queryFn: () => api<AiStatus>('/ai/status'), enabled: open });
  const needsConsent = Boolean(status.data?.available && !status.data.consent.accepted);
  const busy = turns.some((t) => t.busy);

  useEffect(() => {
    if (open && !needsConsent) input.current?.focus();
  }, [open, needsConsent]);
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, and an effect may only return a function.
    void end.current?.scrollIntoView?.({ block: 'nearest' });
  }, [turns]);

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };

  const ask = async (event: FormEvent) => {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    const id = next.current++;
    const patch = (change: (t: Turn) => Turn) => setTurns((list) => list.map((t) => (t.id === id ? change(t) : t)));
    setText('');
    setTurns((list) => [...list, { id, question, answer: '', proposals: [], busy: true }]);
    const onEvent = (e: AiEvent) => {
      if (e.type === 'text') patch((t) => ({ ...t, answer: t.answer + e.delta }));
      if (e.type === 'proposal') patch((t) => ({ ...t, proposals: [...t.proposals, e.proposal] }));
      if (e.type === 'done') patch((t) => ({ ...t, answer: e.answer || t.answer }));
      if (e.type === 'basic') patch((t) => ({ ...t, answer: e.reply.answer, links: e.reply.links }));
    };
    try {
      if ((await streamChat(question, onEvent)) === 'consent') {
        setTurns((list) => list.filter((t) => t.id !== id));
        setText(question);
        void client.invalidateQueries({ queryKey: ['ai-status'] });
      }
    } catch (error) {
      patch((t) => ({ ...t, error: errorText(error) }));
    } finally {
      patch((t) => ({ ...t, busy: false }));
    }
  };

  return (
    <div className="fixed bottom-4 right-4 z-30">
      {open && (
        <section
          role="dialog"
          aria-label={`${assistantName}, the assistant`}
          onKeyDown={(e) => e.key === 'Escape' && close()}
          className="glass fixed inset-x-3 bottom-20 flex max-h-[min(36rem,calc(100dvh-7rem))] flex-col rounded-xl2 shadow-lift sm:inset-x-auto sm:right-4 sm:w-96"
        >
          <div className="flex items-center justify-between gap-2 border-b border-ink/10 px-4 py-2">
            <h2 className="font-display font-semibold text-ink">{assistantName}</h2>
            <button type="button" className="icon-btn" aria-label="Close the assistant" onClick={close}>
              <Icon name="close" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-4" aria-live="polite">
            {status.isError ? (
              <ErrorNote onRetry={() => void status.refetch()}>The assistant could not be loaded.</ErrorNote>
            ) : needsConsent ? (
              <Consent notice={status.data!.consent.notice} onDone={() => void status.refetch()} />
            ) : (
              turns.length === 0 && (
                <p className="text-sm text-ink-soft">
                  {status.data?.available
                    ? 'Ask about your work here. I can prepare changes, and nothing happens until you confirm.'
                    : 'I can point you to the right page. An admin can switch on full answers under Assistant.'}
                </p>
              )
            )}
            <ol className="flex flex-col gap-4">
              {turns.map((t) => (
                <li key={t.id} className="flex flex-col gap-2 text-sm">
                  <p className="ml-8 self-end break-words rounded-xl bg-primary px-3 py-2 text-on-primary">
                    <span className="sr-only">You: </span>
                    {t.question}
                  </p>
                  {t.busy && !t.answer && <p className="text-muted">Thinking…</p>}
                  {t.answer && (
                    <p className="mr-4 whitespace-pre-line break-words text-ink">
                      <span className="sr-only">{assistantName}: </span>
                      {t.answer}
                    </p>
                  )}
                  {t.links && (
                    <ul className="flex flex-wrap gap-2">
                      {t.links.map((l) => (
                        <li key={l.link}>
                          <Link to={l.link} onClick={() => setOpen(false)} className="font-semibold text-primary-strong underline">
                            {l.label}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                  {t.proposals.map((p) => (
                    <ProposalCard key={p.id} proposal={p} />
                  ))}
                  {t.error && <ErrorNote>{t.error}</ErrorNote>}
                </li>
              ))}
            </ol>
            <div ref={end} />
          </div>
          {!needsConsent && (
            <form onSubmit={ask} className="flex items-center gap-2 border-t border-ink/10 p-3">
              <label htmlFor="assistant-question" className="sr-only">
                Your question
              </label>
              <input
                id="assistant-question"
                ref={input}
                value={text}
                maxLength={1000}
                autoComplete="off"
                placeholder="Ask a question"
                onChange={(e) => setText(e.target.value)}
                className="field-glass min-h-11 w-full rounded-xl border px-3 text-ink placeholder:text-muted"
              />
              <Button type="submit" aria-label="Send" disabled={busy || !text.trim()} className="px-3">
                <Icon name="send" />
              </Button>
            </form>
          )}
        </section>
      )}
      <button
        ref={opener}
        type="button"
        aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}
        className="press flex min-h-12 items-center gap-2 rounded-full bg-primary px-4 font-semibold text-on-primary shadow-lift"
      >
        <Icon name="sparkle" />
        <span className="max-sm:sr-only">Ask {assistantName}</span>
      </button>
    </div>
  );
}
