import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api, ApiError, errorText } from '@/lib/api';
import { PRIORITIES } from '@/lib/desk';
import { refreshDeskAi, useTriage, type DeskCard, type Triage, type TriageField } from '@/lib/deskai';
import { refreshDesk } from '@/lib/live';
import { can } from '@/lib/policy';
import { Icon } from '../Icon';
import { Badge, Button, ErrorNote } from '../ui';
import { DeskCardView } from './DeskCardView';

const FIELDS: TriageField[] = ['category', 'priority', 'team', 'tags'];
const NAMES: Record<TriageField, string> = { category: 'Category', priority: 'Priority', team: 'Team', tags: 'Tags' };

function valueOf(t: Triage, field: TriageField) {
  if (field === 'category') return t.category_label || 'None fits';
  if (field === 'priority') return PRIORITIES[t.priority].label;
  if (field === 'team') return t.team?.name ?? 'No team';
  return t.tags.join(', ') || 'No tags';
}

function same(t: Triage, field: TriageField) {
  if (field === 'category') return t.category === t.current.category;
  if (field === 'priority') return t.priority === t.current.priority;
  if (field === 'team') return !t.team || t.team.id === t.current.team;
  return t.tags.every((x) => t.current.tags.includes(x));
}

/** The suggestion itself: what to set, how sure, and why. Pre-ticked items still wait for a person. */
export function TriageBody({ triage: initial, mayMerge }: { triage: Triage; mayMerge: boolean }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const [t, setT] = useState(initial);
  const [picked, setPicked] = useState<Record<TriageField, boolean>>(
    () => Object.fromEntries(FIELDS.map((f) => [f, initial.preselect[f] && !same(initial, f)])) as Record<TriageField, boolean>,
  );
  const [card, setCard] = useState<DeskCard | null>(null);
  const mayDecide = can(user!.role, 'triage.decide');
  const decide = useMutation({
    mutationFn: (body: object) => api<{ triage: Triage }>(`/triage/${t.conversation}`, { method: 'POST', body }),
    onSuccess: (data) => {
      setT(data.triage);
      refreshDesk(client);
      refreshDeskAi(client);
    },
  });
  const merge = useMutation({
    mutationFn: () => api<DeskCard>('/desk-ai/cards', { method: 'POST', body: { kind: 'merge', conversation: t.conversation } }),
    onSuccess: setCard,
  });
  const fields = FIELDS.filter((f) => (f !== 'category' || t.category) && (f !== 'tags' || t.tags.length) && !same(t, f));
  const accept = () => {
    const body: Record<string, unknown> = {};
    for (const f of fields.filter((f) => picked[f])) {
      body[f] = f === 'category' ? t.category : f === 'priority' ? t.priority : f === 'team' ? t.team?.id : t.tags;
    }
    decide.mutate({ accept: body });
  };
  const done = t.status !== 'pending';
  return (
    <div className="flex flex-col gap-3">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={t.overall >= 70 ? 'success' : t.in_queue ? 'warning' : 'info'}>{t.overall}% sure</Badge>
        {t.in_queue && <Badge tone="warning">In the triage queue</Badge>}
        {t.applied.length > 0 && <Badge>Auto-applied: {t.applied.join(', ')}</Badge>}
        <span className="text-muted">{t.source === 'ai' ? 'AI service' : 'Rules'}</span>
      </p>
      {done ? (
        <p className="text-sm text-ink-soft">{t.status === 'confirmed' ? 'A person confirmed this triage.' : 'Dismissed.'}</p>
      ) : fields.length === 0 ? (
        <p className="text-sm text-ink-soft">The conversation already matches the suggestion.</p>
      ) : (
        <fieldset className="flex flex-col gap-2">
          <legend className="sr-only">Suggested changes</legend>
          {fields.map((f) => (
            <label key={f} className="flex min-h-10 cursor-pointer items-start gap-3 rounded-xl border border-ink/10 px-3 py-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 h-5 w-5 shrink-0 accent-primary"
                checked={picked[f]}
                disabled={!mayDecide}
                onChange={(e) => setPicked({ ...picked, [f]: e.target.checked })}
              />
              <span className="min-w-0">
                <span className="font-semibold text-ink">
                  {NAMES[f]}: {valueOf(t, f)}
                </span>{' '}
                <span className="text-muted">({t.confidence[f]}%)</span>
                {t.preselect[f] && <span className="block text-xs text-muted">Pre-ticked: confident enough. It still waits for you.</span>}
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {t.reasons.length > 0 && (
        <ul className="flex flex-col gap-1 text-xs text-ink-soft" aria-label="Reasons">
          {t.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      {t.duplicate && (
        <div className="rounded-xl bg-warning-soft px-3 py-2 text-sm text-ink">
          <p>
            This looks like ticket{' '}
            <Link to={`/tickets/${t.duplicate.id}`} className="font-semibold underline">
              {t.duplicate.number}
            </Link>{' '}
            from the same customer. {t.duplicate_reason}
          </p>
          {mayMerge && !card && (
            <Button variant="secondary" className="mt-2" disabled={merge.isPending} onClick={() => merge.mutate()}>
              Prepare a merge
            </Button>
          )}
          {merge.isError && <ErrorNote>{errorText(merge.error)}</ErrorNote>}
          {card && (
            <div className="mt-2">
              <DeskCardView card={card} onClose={() => setCard(null)} />
            </div>
          )}
        </div>
      )}
      {decide.isError && <ErrorNote>{errorText(decide.error)}</ErrorNote>}
      {mayDecide && !done && (
        <div className="flex flex-wrap gap-2">
          {fields.length > 0 && (
            <Button disabled={decide.isPending || !fields.some((f) => picked[f])} onClick={accept}>
              <Icon name="check" className="h-4 w-4" /> Confirm selected
            </Button>
          )}
          <Button variant="ghost" disabled={decide.isPending} onClick={() => decide.mutate({ dismiss: true })}>
            Dismiss
          </Button>
        </div>
      )}
    </div>
  );
}

/** Smart triage beside a conversation or ticket. Hidden when the feature is off or the role may not see it. */
export function TriageCard({ conversation, mayMerge = false }: { conversation: string; mayMerge?: boolean }) {
  const { user } = useAuth();
  const allowed = can(user!.role, 'triage.read');
  const triage = useTriage(conversation, allowed);
  if (!allowed || !triage.data?.triage) {
    if (triage.isError && !(triage.error instanceof ApiError && triage.error.status === 404)) {
      return <ErrorNote onRetry={() => void triage.refetch()}>Triage could not load.</ErrorNote>;
    }
    return null;
  }
  return (
    <section aria-label="Smart triage" className="glass rounded-xl2 p-5">
      <h2 className="mb-3 flex items-center gap-2 font-display text-lg font-semibold text-ink">
        <Icon name="layers" className="h-5 w-5 text-primary-strong" /> Smart triage
      </h2>
      <TriageBody key={triage.dataUpdatedAt} triage={triage.data.triage} mayMerge={mayMerge} />
    </section>
  );
}
