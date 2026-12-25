import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ChartCard } from '@/components/ChartCard';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { GoldenRules } from '@/components/deskai/GoldenRules';
import { Icon } from '@/components/Icon';
import {
  Badge,
  Button,
  Card,
  DataTable,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  SelectField,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import type { Candidate, QADashboard, Review, ScoreItem } from '@/lib/deskai';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';

const SCORE_LABEL = ['Missed', 'Partly', 'Done'];
const refreshQa = (client: ReturnType<typeof useQueryClient>) => void client.invalidateQueries({ queryKey: ['qa'] });

function Tabs({ tab, set, tabs }: { tab: string; set: (t: string) => void; tabs: [string, string][] }) {
  return (
    <div role="group" aria-label="Sections" className="mb-5 flex flex-wrap gap-2">
      {tabs.map(([key, label]) => (
        <button
          key={key}
          type="button"
          aria-pressed={tab === key}
          onClick={() => set(key)}
          className={`press inline-flex min-h-10 items-center rounded-full border px-4 text-sm font-semibold ${
            tab === key ? 'border-primary bg-primary-soft text-primary-strong' : 'glass-pill text-ink-soft'
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

function ReviewList({ status, empty }: { status: string; empty: string }) {
  const reviews = useQuery({
    queryKey: ['qa', 'reviews', status],
    queryFn: () => api<{ results: Review[] }>(`/qa/reviews${status ? `?status=${status}` : ''}`),
  });
  if (reviews.isPending) return <PageLoader />;
  if (reviews.isError) return <ErrorNote onRetry={() => void reviews.refetch()}>We could not load the reviews.</ErrorNote>;
  if (!reviews.data.results.length) return <EmptyState title="Nothing here">{empty}</EmptyState>;
  return (
    <DataTable
      caption="Reviews"
      rows={reviews.data.results}
      columns={[
        {
          label: 'Call or chat',
          cell: (r) => (
            <Link to={`/qa/${r.id}`} className="font-semibold text-primary-strong underline">
              {r.title || 'Review'}
            </Link>
          ),
        },
        { label: 'Agent', cell: (r) => r.agent.name },
        { label: 'Score', className: 'tabular-nums', cell: (r) => `${r.total} / 100` },
        { label: 'AI pre-score', className: 'tabular-nums', cell: (r) => `${r.ai_total}` },
        {
          label: 'Status',
          cell: (r) => <Badge tone={r.status === 'final' ? 'success' : 'warning'}>{r.status === 'final' ? 'Final' : 'Draft'}</Badge>,
        },
        { label: 'Date', cell: (r) => formatTime(r.created_at) },
      ]}
    />
  );
}

function Candidates() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const list = useQuery({ queryKey: ['qa', 'candidates'], queryFn: () => api<{ results: Candidate[] }>('/qa/candidates') });
  const score = useMutation({
    mutationFn: (c: Candidate) =>
      api<Review>('/qa/reviews', { method: 'POST', body: { [c.kind === 'call' ? 'call' : 'conversation']: c.id } }),
    onSuccess: (r) => {
      refreshQa(client);
      navigate(`/qa/${r.id}`);
    },
  });
  if (list.isPending) return <PageLoader />;
  if (list.isError) return <ErrorNote onRetry={() => void list.refetch()}>We could not load what to review.</ErrorNote>;
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Not reviewed yet</h2>
      <p className="mt-1 text-sm text-muted">A pre-score is only a draft. You check each item, change what is wrong and finalise it.</p>
      {score.isError && <ErrorNote>{problemText(score.error)}</ErrorNote>}
      {!list.data.results.length && <p className="mt-3 text-sm text-muted">Everything recent has a review.</p>}
      <ul className="mt-3 divide-y divide-ink/10">
        {list.data.results.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span className="min-w-0">
              <span className="block font-semibold text-ink">{c.title}</span>
              <span className="block text-ink-soft">
                {c.kind === 'call' ? 'Call' : /^CD-\d+ · /.test(c.title) ? 'Ticket' : 'Conversation'} · {c.agent || 'Not assigned'} ·{' '}
                {formatTime(c.at)}
              </span>
            </span>
            <Button variant="secondary" disabled={score.isPending} onClick={() => score.mutate(c)} aria-label={`Pre-score ${c.title}`}>
              Pre-score
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Dashboard() {
  const dash = useQuery({ queryKey: ['qa', 'dashboard'], queryFn: () => api<QADashboard>('/qa/dashboard') });
  if (dash.isPending) return <PageLoader />;
  if (dash.isError) return <ErrorNote onRetry={() => void dash.refetch()}>We could not load the dashboard.</ErrorNote>;
  const d = dash.data;
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <p className="text-sm text-muted">Final reviews</p>
          <p className="font-display text-3xl font-semibold tabular-nums text-ink">{d.final}</p>
        </Card>
        <Card>
          <p className="text-sm text-muted">Drafts to check</p>
          <p className="font-display text-3xl font-semibold tabular-nums text-ink">{d.drafts}</p>
        </Card>
      </div>
      {d.coach.length > 0 && (
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Coach these first</h2>
          <ul className="mt-2 flex flex-col gap-1 text-sm text-ink-soft">
            {d.coach.map((c) => (
              <li key={c.key}>
                <span className="font-semibold text-ink">{c.label}</span>: {c.percent}% of the possible points
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="grid gap-5 lg:grid-cols-2">
        <ChartCard
          chart={{
            key: 'items',
            title: 'Score per item',
            x_label: 'Item',
            y_label: '% of points',
            points: d.items.map((i) => ({ x: i.label, y: i.percent })),
          }}
        />
        <ChartCard
          chart={{
            key: 'trend',
            title: 'Average score per week',
            x_label: 'Week of',
            y_label: 'Average',
            points: d.trend.map((t) => ({ x: t.week.slice(5), y: t.average ?? 0 })),
          }}
        />
      </div>
      <DataTable
        caption="Average per agent"
        rows={d.agents}
        columns={[
          { label: 'Agent', cell: (a) => a.name },
          { label: 'Final reviews', className: 'tabular-nums', cell: (a) => a.reviews },
          { label: 'Average', className: 'tabular-nums', cell: (a) => `${a.average} / 100` },
        ]}
      />
    </div>
  );
}

function ScorecardEditor() {
  const client = useQueryClient();
  const card = useQuery({ queryKey: ['qa', 'scorecard'], queryFn: () => api<{ items: ScoreItem[] }>('/qa/scorecard') });
  const [items, setItems] = useState<ScoreItem[] | null>(null);
  const save = useMutation({
    mutationFn: (next: ScoreItem[]) => api<{ items: ScoreItem[] }>('/qa/scorecard', { method: 'PUT', body: { items: next } }),
    onSuccess: (data) => {
      setItems(data.items);
      refreshQa(client);
    },
  });
  if (card.isPending) return <PageLoader />;
  if (card.isError) return <ErrorNote onRetry={() => void card.refetch()}>We could not load the scorecard.</ErrorNote>;
  const rows = items ?? card.data.items;
  const total = rows.reduce((sum, i) => sum + i.weight, 0);
  const change = (i: number, values: Partial<ScoreItem>) => setItems(rows.map((r, j) => (j === i ? { ...r, ...values } : r)));
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Scorecard</h2>
      <p className="mt-1 text-sm text-muted">Each item scores 0, 1 or 2; the weights decide how much it counts. They add up to {total}.</p>
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      <ul className="mt-3 flex flex-col gap-3">
        {rows.map((item, i) => (
          <li key={item.key} className="grid gap-2 rounded-xl border border-ink/10 p-3 sm:grid-cols-[minmax(0,1fr)_8rem_auto] sm:items-end">
            <TextField label={`Item ${i + 1}`} value={item.label} onChange={(e) => change(i, { label: e.target.value })} />
            <TextField
              label="Weight"
              type="number"
              min={1}
              max={100}
              value={item.weight}
              onChange={(e) => change(i, { weight: Number(e.target.value) })}
            />
            <Button
              variant="ghost"
              aria-label={`Remove ${item.label}`}
              disabled={rows.length <= 1}
              onClick={() => setItems(rows.filter((_, j) => j !== i))}
            >
              <Icon name="trash" className="h-4 w-4" />
            </Button>
            <TextField label="What a full score looks like" value={item.hint} onChange={(e) => change(i, { hint: e.target.value })} />
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="secondary"
          disabled={rows.length >= 12}
          onClick={() => setItems([...rows, { key: `item_${rows.length + 1}`, label: 'New item', hint: '', weight: 10 }])}
        >
          <Icon name="plus" className="h-4 w-4" /> Add item
        </Button>
        <Button disabled={save.isPending} onClick={() => save.mutate(rows)}>
          {save.isPending ? 'Saving…' : 'Save scorecard'}
        </Button>
      </div>
      <p className="mt-2 text-xs text-muted">New pre-scores use the new scorecard; finished reviews keep theirs.</p>
    </Card>
  );
}

/** /qa: supervisors review and coach; agents and reps see their own final scores. */
export function QualityPage() {
  useDocumentTitle('Quality');
  const { user } = useAuth();
  const reviewer = can(user!.role, 'qa.review');
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || (reviewer ? 'review' : 'mine');
  const set = (t: string) => setParams({ tab: t }, { replace: true });
  return (
    <>
      <PageHeader
        title="Quality"
        intro={
          reviewer
            ? 'Desk AI pre-scores calls and chats from their transcripts, with the quotes it used. You decide the score.'
            : 'Your finalised scores and the feedback from your supervisor.'
        }
      />
      <div className="mb-4">
        <GoldenRules compact />
      </div>
      {reviewer ? (
        <>
          <Tabs
            tab={tab}
            set={set}
            tabs={[
              ['review', 'To review'],
              ['final', 'Finalised'],
              ['dashboard', 'Dashboard'],
              ...(can(user!.role, 'qa.scorecard') ? ([['scorecard', 'Scorecard']] as [string, string][]) : []),
            ]}
          />
          {tab === 'review' && (
            <div className="flex flex-col gap-5">
              <ReviewList status="draft" empty="No drafts waiting. Pre-score a call or chat below." />
              <Candidates />
            </div>
          )}
          {tab === 'final' && <ReviewList status="final" empty="Nothing finalised yet." />}
          {tab === 'dashboard' && <Dashboard />}
          {tab === 'scorecard' && <ScorecardEditor />}
        </>
      ) : (
        <ReviewList status="final" empty="No finalised scores yet. Your supervisor finalises them." />
      )}
    </>
  );
}

/** /qa/:id: one review. The AI's score is a draft; only a supervisor or admin changes and finalises it. */
export function ReviewPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const client = useQueryClient();
  const review = useQuery({ queryKey: ['qa', 'review', id], queryFn: () => api<Review>(`/qa/reviews/${id}`) });
  const [scores, setScores] = useState<Record<string, number> | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [finalising, setFinalising] = useState(false);
  const save = useMutation({
    mutationFn: (finalise: boolean) =>
      api<Review>(`/qa/reviews/${id}`, {
        method: 'PATCH',
        body: { scores: scores ?? review.data!.scores, feedback: feedback ?? review.data!.feedback, ...(finalise && { finalise: true }) },
      }),
    onSuccess: (r) => {
      client.setQueryData(['qa', 'review', id], r);
      setScores(null);
      setFeedback(null);
      setFinalising(false);
      refreshQa(client);
    },
  });
  const r = review.data;
  useDocumentTitle(r ? `Review: ${r.title}` : undefined);
  if (review.isPending) return <PageLoader />;
  if (!r) return <ErrorNote onRetry={() => void review.refetch()}>We could not open this review.</ErrorNote>;
  const editable = can(user!.role, 'qa.review') && r.status === 'draft';
  const current = scores ?? r.scores;
  const weightSum = r.items.reduce((s, i) => s + i.weight, 0) || 1;
  const total = Math.round((100 * r.items.reduce((s, i) => s + i.weight * (current[i.key] ?? 0), 0)) / (2 * weightSum));
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <>
      <Link to="/qa" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Quality
      </Link>
      <PageHeader
        title={r.title || 'Review'}
        intro={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={r.status === 'final' ? 'success' : 'warning'}>{r.status === 'final' ? 'Final' : 'Draft'}</Badge>
            <span>
              {r.agent.name} · AI pre-score {r.ai_total} ({r.source === 'ai' ? 'AI service' : 'rules'})
              {r.finalised_by && ` · finalised by ${r.finalised_by}`}
            </span>
          </span>
        }
      />
      {r.ticket && (
        <p className="mb-4 text-sm text-ink-soft">
          Reviewing ticket{' '}
          <Link to={`/tickets/${r.ticket.id}`} className="font-semibold text-primary-strong underline">
            {r.ticket.number}
          </Link>
          : its replies and notes, scored on the same scorecard as calls.
        </p>
      )}
      {save.isError && (
        <div className="mb-4">
          <ErrorNote>{problemText(save.error)}</ErrorNote>
        </div>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-4">
          {r.items.map((item) => {
            const ai = r.ai_scores[item.key];
            return (
              <Card key={item.key}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="font-display text-base font-semibold text-ink">
                      {item.label} <span className="text-sm font-normal text-muted">(weight {item.weight})</span>
                    </h2>
                    <p className="text-sm text-muted">{item.hint}</p>
                  </div>
                  {editable ? (
                    <div className="w-full sm:w-56">
                      <SelectField
                        label={`Score for ${item.label}`}
                        value={String(current[item.key] ?? 0)}
                        onChange={(e) => setScores({ ...current, [item.key]: Number(e.target.value) })}
                      >
                        {SCORE_LABEL.map((label, n) => (
                          <option key={n} value={n}>
                            {n}: {label}
                          </option>
                        ))}
                      </SelectField>
                    </div>
                  ) : (
                    <Badge tone={(current[item.key] ?? 0) === 2 ? 'success' : (current[item.key] ?? 0) === 1 ? 'warning' : 'danger'}>
                      {current[item.key] ?? 0} / 2
                    </Badge>
                  )}
                </div>
                {ai && (
                  <div className="mt-3 rounded-xl bg-canvas-deep px-3 py-2 text-sm">
                    <p className="text-ink-soft">
                      <span className="font-semibold text-ink">AI said {ai.score} / 2:</span> {ai.reason}
                    </p>
                    {ai.evidence.length > 0 && (
                      <ul className="mt-1 flex flex-col gap-1 text-ink-soft" aria-label={`Evidence for ${item.label}`}>
                        {ai.evidence.map((q) => (
                          <li key={q} className="break-words">
                            “{q}”
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
        <div className="flex flex-col gap-4">
          <Card>
            <p className="text-sm text-muted">Score</p>
            <p className="font-display text-4xl font-semibold tabular-nums text-ink">{editable ? total : r.total} / 100</p>
            {editable ? (
              <>
                <div className="mt-3">
                  <TextAreaField
                    label="Feedback for the agent"
                    value={feedback ?? r.feedback}
                    error={errors.feedback}
                    onChange={(e) => setFeedback(e.target.value)}
                  />
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="secondary" disabled={save.isPending} onClick={() => save.mutate(false)}>
                    Save draft
                  </Button>
                  <Button disabled={save.isPending} onClick={() => setFinalising(true)}>
                    Finalise
                  </Button>
                </div>
              </>
            ) : (
              r.feedback && <p className="mt-3 whitespace-pre-line break-words text-sm text-ink-soft">{r.feedback}</p>
            )}
          </Card>
          <Card>
            <h2 className="font-display text-lg font-semibold text-ink">Transcript</h2>
            <p className="text-xs text-muted">Calls are simulated: this is the sample transcript. Personal numbers are not shown.</p>
            <ul className="mt-2 flex max-h-96 flex-col gap-1.5 overflow-y-auto text-sm" tabIndex={0} aria-label="Transcript">
              {r.lines.map((l, i) => (
                <li key={i} className="break-words text-ink-soft">
                  <span className="font-semibold capitalize text-ink">{l.who}:</span> {l.text}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
      {finalising && (
        <ConfirmDialog
          title="Finalise this review?"
          okLabel="Finalise"
          busy={save.isPending}
          onConfirm={() => save.mutate(true)}
          onCancel={() => setFinalising(false)}
        >
          {r.agent.name} sees the score ({total} / 100) and your feedback. It cannot be changed afterwards.
        </ConfirmDialog>
      )}
    </>
  );
}
