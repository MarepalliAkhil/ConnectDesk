import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { api, ApiError, problemText } from '@/lib/api';
import type { Coaching, PlaybookItem, ScoreReason } from '@/lib/deskai';
import { can } from '@/lib/policy';
import { Icon } from '../Icon';
import { Badge, Button, ErrorNote, PageLoader, SuccessNote, TextAreaField, TextField } from '../ui';

const scoreTone = (score: number) => (score >= 70 ? 'success' : score >= 40 ? 'accent' : 'neutral');

export function LeadScore({ score }: { score: number }) {
  return (
    <Badge tone={scoreTone(score)}>
      <span className="sr-only">Lead score </span>
      {score}
    </Badge>
  );
}

/** Why a lead has its score: each reason with its points, adding up to the score. */
export function ScoreReasons({ score, reasons }: { score: number; reasons: ScoreReason[] }) {
  return (
    <div>
      <p className="flex items-center gap-2 text-sm">
        <span className="text-muted">Lead score</span>
        <span className="font-display text-2xl font-semibold tabular-nums text-ink">{score}</span>
        <span className="text-muted">/ 100</span>
      </p>
      <ul className="mt-1 flex flex-col gap-0.5 text-sm text-ink-soft" aria-label="Why this score">
        {reasons.map((r) => (
          <li key={r.text} className="flex justify-between gap-3">
            <span className="min-w-0 break-words">{r.text}</span>
            <span className="shrink-0 tabular-nums">{r.points > 0 ? `+${r.points}` : r.points}</span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-muted">Worked out again after every call outcome.</p>
    </div>
  );
}

/** After a sales call: objections found in what the lead said, the playbook's answers, and a follow-up draft. */
export function CoachingBox({ attempt }: { attempt: string }) {
  const { user } = useAuth();
  const allowed = can(user!.role, 'coaching.read');
  const [copied, setCopied] = useState(false);
  const coaching = useQuery({
    queryKey: ['desk-ai', 'coaching', attempt],
    queryFn: () => api<Coaching>(`/sales/attempts/${attempt}/coaching`),
    enabled: allowed,
    retry: false,
  });
  if (!allowed || (coaching.error instanceof ApiError && coaching.error.status === 404)) return null;
  if (coaching.isPending) return <PageLoader label="Looking at the call" />;
  const c = coaching.data?.coaching;
  if (!c)
    return coaching.data ? <p className="text-sm text-muted">Nothing to coach: this call has no outcome or nobody answered.</p> : null;
  return (
    <section aria-label="Sales coaching" className="flex flex-col gap-3 rounded-xl border border-primary/30 bg-primary-soft/40 px-3 py-3">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
        <Icon name="sparkle" className="h-4 w-4 text-primary-strong" /> Coaching for this call
      </h3>
      <p className="text-xs text-muted">{c.label}</p>
      {c.objections.length ? (
        <ul className="flex flex-col gap-2" aria-label="Objections">
          {c.objections.map((o) => (
            <li key={o.key} className="text-sm">
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone="warning">{o.label}</Badge>
                <span className="break-words text-ink-soft">“{o.quote}”</span>
              </p>
              <p className="mt-1 break-words text-ink">{o.response}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-ink-soft">No objection heard.</p>
      )}
      {c.follow_up && (
        <div>
          <p className="text-sm font-semibold text-ink">Follow-up message draft</p>
          <p className="mt-1 whitespace-pre-line break-words rounded-xl bg-surface px-3 py-2 text-sm text-ink-soft">{c.follow_up}</p>
          <Button
            variant="secondary"
            className="mt-2"
            onClick={() =>
              void navigator.clipboard
                ?.writeText(c.follow_up)
                .then(() => setCopied(true))
                .catch(() => undefined)
            }
          >
            {copied ? 'Copied' : 'Copy the draft'}
          </Button>
          <p className="mt-1 text-xs text-muted">Nothing is sent. Fill in any [confirm …] before you use it.</p>
        </div>
      )}
    </section>
  );
}

/** Supervisors keep the answers to objections; the AI may only find objections, never write the answer. */
export function PlaybookEditor() {
  const client = useQueryClient();
  const playbook = useQuery({
    queryKey: ['desk-ai', 'playbook'],
    queryFn: () => api<{ items: PlaybookItem[] }>('/sales/playbook'),
    retry: false,
  });
  const [rows, setRows] = useState<(PlaybookItem & { text: string })[] | null>(null);
  const save = useMutation({
    mutationFn: (items: PlaybookItem[]) => api<{ items: PlaybookItem[] }>('/sales/playbook', { method: 'PUT', body: { items } }),
    onSuccess: (data) => {
      client.setQueryData(['desk-ai', 'playbook'], data);
      setRows(null);
    },
  });
  if (playbook.isPending) return <PageLoader />;
  if (playbook.isError) return <ErrorNote onRetry={() => void playbook.refetch()}>We could not load the playbook.</ErrorNote>;
  const list = rows ?? playbook.data.items.map((p) => ({ ...p, text: p.keywords.join(', ') }));
  const change = (i: number, values: Partial<(typeof list)[number]>) => setRows(list.map((r, j) => (j === i ? { ...r, ...values } : r)));
  return (
    <div className="mt-3 flex flex-col gap-3">
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      {save.isSuccess && !rows && <SuccessNote>Playbook saved.</SuccessNote>}
      {list.map((p, i) => (
        <fieldset key={p.key} className="min-w-0 rounded-xl border border-ink/10 p-3">
          <legend className="px-1 text-sm font-semibold text-ink">{p.label}</legend>
          <div className="flex flex-col gap-2">
            <TextField label="Name" value={p.label} onChange={(e) => change(i, { label: e.target.value })} />
            <TextAreaField
              label={`Words that show ${p.label.toLowerCase()}`}
              hint="Separate them with commas."
              className="!min-h-16"
              value={p.text}
              onChange={(e) => change(i, { text: e.target.value })}
            />
            <TextAreaField
              label={`Suggested answer to ${p.label.toLowerCase()}`}
              className="!min-h-20"
              value={p.response}
              onChange={(e) => change(i, { response: e.target.value })}
            />
          </div>
        </fieldset>
      ))}
      <Button
        className="self-start"
        disabled={save.isPending}
        onClick={() =>
          save.mutate(
            list.map(({ text, ...p }) => ({
              ...p,
              keywords: text
                .split(',')
                .map((w) => w.trim())
                .filter(Boolean),
            })),
          )
        }
      >
        {save.isPending ? 'Saving…' : 'Save playbook'}
      </Button>
    </div>
  );
}
