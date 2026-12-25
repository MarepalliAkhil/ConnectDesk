import { useId, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api, ApiError, errorText } from '@/lib/api';
import {
  insertReply,
  MOODS,
  phraseText,
  sendFeedback,
  useAssist,
  type Assist,
  type Bullet,
  type DeskCard,
  type NextAction,
  type Sentiment,
  type Tone,
} from '@/lib/deskai';
import { can } from '@/lib/policy';
import { Icon } from '../Icon';
import { Badge, Button, ErrorNote, PageLoader } from '../ui';
import { DeskCardView } from './DeskCardView';

const TONES: { key: Tone; label: string }[] = [
  { key: 'friendly', label: 'Friendly' },
  { key: 'formal', label: 'Formal' },
  { key: 'short', label: 'Short' },
];

export function Bullets({ bullets, label }: { bullets: Bullet[]; label: string }) {
  return (
    <ul className="flex flex-col gap-1.5 text-sm text-ink-soft" aria-label={label}>
      {bullets.map((b, i) => (
        <li key={i} className="flex gap-2">
          <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
          <span className="min-w-0 break-words">
            {b.text}
            {b.links.length > 0 && (
              <span className="ml-1 inline-flex flex-wrap gap-x-2">
                {b.links.map((l) => (
                  <Link key={l.to} to={l.to} className="font-semibold text-primary-strong underline">
                    {l.label}
                  </Link>
                ))}
              </span>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function MoodLine({ sentiment }: { sentiment: Pick<Sentiment, 'label' | 'phrases'> }) {
  const mood = MOODS[sentiment.label];
  return (
    <div className="flex flex-col gap-1.5">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted">Mood now:</span>
        <Badge tone={mood.tone}>{mood.label}</Badge>
      </p>
      {sentiment.phrases.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm text-ink-soft" aria-label="Phrases behind the mood">
          {sentiment.phrases.slice(0, 4).map((p) => (
            <li key={phraseText(p)} className="break-words">
              “{phraseText(p)}”
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2 border-t border-ink/10 pt-3 first:border-0 first:pt-0">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

/** One suggested step: clicking it only prepares a card; the card does the work once confirmed. */
function ActionRow({ action, conversation }: { action: NextAction; conversation: string }) {
  const [card, setCard] = useState<DeskCard | null>(null);
  const prepare = useMutation({
    mutationFn: () => api<DeskCard>('/desk-ai/cards', { method: 'POST', body: { kind: action.kind, conversation } }),
    onSuccess: setCard,
  });
  return (
    <li className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 text-sm">
          <span className="block font-semibold text-ink">{action.label}</span>
          {action.reason && <span className="block break-words text-ink-soft">{action.reason}</span>}
        </span>
        {!card && (
          <Button variant="secondary" disabled={prepare.isPending} onClick={() => prepare.mutate()} aria-label={`Prepare: ${action.label}`}>
            Prepare
          </Button>
        )}
      </div>
      {prepare.isError && <ErrorNote>{errorText(prepare.error)}</ErrorNote>}
      {card && <DeskCardView card={card} onClose={() => setCard(null)} />}
    </li>
  );
}

function Replies({
  data,
  conversation,
  tone,
  setTone,
  mayInsert,
}: {
  data: Assist;
  conversation: string;
  tone: Tone;
  setTone: (t: Tone) => void;
  mayInsert: boolean;
}) {
  const name = useId();
  const [inserted, setInserted] = useState<number | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const { replies } = data;
  return (
    <>
      <fieldset>
        <legend className="mb-1 text-xs text-muted">Tone</legend>
        <div className="inline-flex rounded-xl border border-ink/15 bg-canvas p-1">
          {TONES.map((t) => (
            <label
              key={t.key}
              className={`flex min-h-10 cursor-pointer items-center rounded-lg px-3 text-sm font-semibold has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary ${
                tone === t.key ? 'bg-surface text-ink shadow-card' : 'text-ink-soft'
              }`}
            >
              <input type="radio" name={name} className="sr-only" checked={tone === t.key} onChange={() => setTone(t.key)} />
              {t.label}
            </label>
          ))}
        </div>
      </fieldset>
      {dismissed ? (
        <p className="text-sm text-muted">Hidden. Write your own answer below.</p>
      ) : (
        <ol className="flex flex-col gap-3" aria-label="Suggested replies">
          {replies.options.map((o, i) => (
            <li key={i} className="rounded-xl border border-ink/10 bg-surface/70 p-3">
              <p className="whitespace-pre-line break-words text-sm text-ink">{o.text}</p>
              {o.cites.length > 0 && (
                <p className="mt-2 text-xs text-muted">
                  Cites:{' '}
                  {o.cites.map((c, j) => (
                    <span key={c.id}>
                      {j > 0 && ', '}
                      <Link to={`/kb/${c.id}`} className="font-semibold text-primary-strong underline">
                        {c.title}
                      </Link>
                    </span>
                  ))}
                </p>
              )}
              {o.placeholders.length > 0 && (
                <p className="mt-2 text-xs font-semibold text-warning">Fill in before sending: {o.placeholders.join(', ')}</p>
              )}
              {mayInsert && (
                <Button
                  variant="secondary"
                  className="mt-2"
                  aria-label={`Insert reply ${i + 1} into your answer`}
                  onClick={() => {
                    if (insertReply(conversation, o.text)) {
                      setInserted(i);
                      void sendFeedback(replies.suggestion, true);
                    }
                  }}
                >
                  <Icon name="edit" className="h-4 w-4" /> {inserted === i ? 'Inserted' : 'Insert'}
                </Button>
              )}
            </li>
          ))}
        </ol>
      )}
      {mayInsert && !dismissed && inserted === null && (
        <Button
          variant="ghost"
          className="self-start"
          onClick={() => {
            setDismissed(true);
            void sendFeedback(replies.suggestion, false);
          }}
        >
          None of these
        </Button>
      )}
      <p className="text-xs text-muted">
        {replies.source === 'ai' ? 'Written by the AI service from public help articles.' : 'Built by rules from public help articles.'}{' '}
        Inserting only fills your answer box; you send it yourself.
      </p>
    </>
  );
}

/** Desk AI beside a ticket or a chat: who the customer is, their mood, replies to choose from and next steps. */
export function AssistPanel({ conversation, mayReply }: { conversation: string; mayReply: boolean }) {
  const { user } = useAuth();
  const allowed = can(user!.role, 'deskai.assist');
  const [tone, setTone] = useState<Tone>('friendly');
  const assist = useAssist(conversation, tone, allowed);
  if (!allowed) return null;
  if (assist.error instanceof ApiError && assist.error.status === 404) return null; // switched off
  const data = assist.data;
  const risk = data?.sentiment.risk;
  const actions = data?.actions.filter((a) => a.kind !== 'kb_draft') ?? [];
  return (
    <section aria-label="Desk AI assist" className="glass flex flex-col gap-4 rounded-xl2 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-display text-lg font-semibold text-ink">
          <Icon name="sparkle" className="h-5 w-5 text-primary-strong" /> Desk AI
        </h2>
        <span className="flex flex-wrap gap-1.5">
          {risk?.level === 'high' && <Badge tone="danger">Risk of escalation</Badge>}
          <Badge tone="info">Suggestions only</Badge>
        </span>
      </div>
      {assist.isPending && <PageLoader label="Reading the conversation" />}
      {assist.isError && !(assist.error instanceof ApiError && assist.error.status === 404) && (
        <ErrorNote onRetry={() => void assist.refetch()}>Desk AI could not read this conversation.</ErrorNote>
      )}
      {data && (
        <>
          <p className="text-xs text-muted">{data.notice}</p>
          <Section title="Customer">
            <Bullets bullets={data.summary.bullets} label="Customer summary" />
          </Section>
          <Section title="Sentiment">
            <MoodLine sentiment={data.sentiment} />
            {risk && risk.level !== 'low' && risk.reasons.length > 0 && (
              <p className="text-sm text-ink-soft">
                <span className="font-semibold text-ink">Why it may escalate:</span> {risk.reasons.join(' ')}
              </p>
            )}
          </Section>
          {data.replies.articles.length > 0 && (
            <Section title="Relevant articles">
              <ul className="flex flex-col gap-2" aria-label="Relevant articles">
                {data.replies.articles.slice(0, 3).map((a) => (
                  <li key={a.id} className="text-sm">
                    <Link to={`/kb/${a.id}`} className="font-semibold text-primary-strong underline">
                      {a.title}
                    </Link>
                    <span className="ml-2 text-xs text-muted">{Math.round(a.coverage * 100)}% of the words match</span>
                    {a.excerpt && (
                      <span className="mt-0.5 block line-clamp-2 break-words text-ink-soft">{a.excerpt.replace(/[*_`#]/g, '')}</span>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <Section title="Suggested replies">
            <Replies data={data} conversation={conversation} tone={tone} setTone={setTone} mayInsert={mayReply} />
          </Section>
          {actions.length > 0 && (
            <Section title="Next best actions">
              <ul className="flex flex-col gap-3" aria-label="Next best actions">
                {actions.map((a) => (
                  <ActionRow key={a.kind} action={a} conversation={conversation} />
                ))}
              </ul>
            </Section>
          )}
        </>
      )}
    </section>
  );
}
