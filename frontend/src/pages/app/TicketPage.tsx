import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { CustomerCard } from '@/components/CustomerCard';
import { AssistPanel } from '@/components/deskai/AssistPanel';
import { DeskCardView } from '@/components/deskai/DeskCardView';
import { TriageCard } from '@/components/deskai/TriageCard';
import { Icon } from '@/components/Icon';
import { SlaTimers } from '@/components/Sla';
import { Composer, Messages } from '@/components/Thread';
import { Badge, Button, Card, ErrorNote, PageHeader, PageLoader, SelectField } from '@/components/ui';
import { api, problemText } from '@/lib/api';
import { assignableIn, CHANNELS, PRIORITIES, TICKET_STATUS, TICKET_TYPES, useTeams } from '@/lib/desk';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { refreshDesk } from '@/lib/live';
import { can } from '@/lib/policy';
import type { DeskCard } from '@/lib/deskai';
import type { TicketDetail } from '@/lib/types';

type Change = (body: object) => void;

function Properties({ t, busy, change }: { t: TicketDetail; busy: boolean; change: Change | null }) {
  const teams = useTeams();
  if (!change) {
    return (
      <dl className="grid grid-cols-2 gap-3 text-sm">
        {[
          ['Status', t.status_label],
          ['Priority', PRIORITIES[t.priority].label],
          ['Type', TICKET_TYPES[t.type]],
          ['Team', t.team.name],
          ['Assignee', t.assignee?.name ?? 'Nobody'],
        ].map(([label, value]) => (
          <div key={label}>
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium text-ink">{value}</dd>
          </div>
        ))}
      </dl>
    );
  }
  const field = (name: 'status' | 'priority' | 'type') => ({
    value: t[name],
    disabled: busy,
    onChange: (e: { target: { value: string } }) => change({ [name]: e.target.value }),
  });
  return (
    <div className="flex flex-col gap-3">
      <SelectField label="Status" {...field('status')}>
        {Object.entries(TICKET_STATUS).map(([key, s]) => (
          <option key={key} value={key}>
            {s.label}
          </option>
        ))}
      </SelectField>
      <SelectField label="Priority" {...field('priority')}>
        {Object.entries(PRIORITIES).map(([key, p]) => (
          <option key={key} value={key}>
            {p.label}
          </option>
        ))}
      </SelectField>
      <SelectField
        label="Assignee"
        value={t.assignee?.id ?? ''}
        disabled={busy}
        onChange={(e) => change({ assignee: e.target.value || null })}
      >
        <option value="">Nobody</option>
        {assignableIn(teams.data, t.team.id).map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </SelectField>
      <SelectField label="Team" value={t.team.id} disabled={busy} onChange={(e) => change({ team: e.target.value })}>
        {(teams.data?.results ?? [t.team]).map((team) => (
          <option key={team.id} value={team.id}>
            {team.name}
          </option>
        ))}
      </SelectField>
      <SelectField label="Type" {...field('type')}>
        {Object.entries(TICKET_TYPES).map(([key, label]) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </SelectField>
    </div>
  );
}

/** The same customer's other tickets; a duplicate among them can be merged into this one. */
function OtherTickets({ t, mayMerge }: { t: TicketDetail; mayMerge: boolean }) {
  const client = useQueryClient();
  const [other, setOther] = useState<TicketDetail['other_tickets'][number] | null>(null);
  const merge = useMutation({
    mutationFn: (id: string) => api(`/tickets/${t.id}/merge`, { method: 'POST', body: { other: id } }),
    onSuccess: () => {
      setOther(null);
      refreshDesk(client);
    },
  });
  if (!t.other_tickets.length) return null;
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Other tickets of {t.contact.name}</h2>
      <ul className="mt-2 divide-y divide-ink/10">
        {t.other_tickets.map((o) => (
          <li key={o.id} className="flex items-center justify-between gap-2 py-2 text-sm">
            <span className="min-w-0">
              <Link to={`/tickets/${o.id}`} className="font-semibold text-primary-strong underline">
                {o.number}
              </Link>
              <span className="block break-words text-ink-soft">
                {o.subject} ({o.status_label})
              </span>
            </span>
            {mayMerge && (
              <Button variant="ghost" aria-label={`Merge ${o.number} into this ticket`} onClick={() => setOther(o)}>
                Merge
              </Button>
            )}
          </li>
        ))}
      </ul>
      {other && (
        <ConfirmDialog
          title={`Merge ${other.number} into ${t.number}?`}
          okLabel="Merge tickets"
          busy={merge.isPending}
          error={merge.isError ? problemText(merge.error) : undefined}
          onConfirm={() => merge.mutate(other.id)}
          onCancel={() => {
            merge.reset();
            setOther(null);
          }}
        >
          Its messages move here, and {other.number} is closed. This cannot be undone.
        </ConfirmDialog>
      )}
    </Card>
  );
}

/** A solved ticket can become a help article: a draft, made only when an editor confirms the card. */
function SuggestArticle({ ticket }: { ticket: string }) {
  const [card, setCard] = useState<DeskCard | null>(null);
  const suggest = useMutation({
    mutationFn: () => api<DeskCard>('/kb/suggest', { method: 'POST', body: { ticket } }),
    onSuccess: setCard,
  });
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Help article</h2>
      <p className="mt-1 text-sm text-ink-soft">Turn what solved this into a draft article. Names, emails and numbers are left out.</p>
      {suggest.isError && <ErrorNote>{problemText(suggest.error)}</ErrorNote>}
      {card ? (
        <div className="mt-3">
          <DeskCardView card={card} onClose={() => setCard(null)} />
        </div>
      ) : (
        <Button variant="secondary" className="mt-3" disabled={suggest.isPending} onClick={() => suggest.mutate()}>
          Suggest an article
        </Button>
      )}
    </Card>
  );
}

export function TicketPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const client = useQueryClient();
  const ticket = useQuery({ queryKey: ['ticket', id], queryFn: () => api<TicketDetail>(`/tickets/${id}`), refetchInterval: 20_000 });
  const update = useMutation({
    mutationFn: (body: object) => api<TicketDetail>(`/tickets/${id}`, { method: 'PATCH', body }),
    onSuccess: (data) => {
      client.setQueryData(['ticket', id], data);
      refreshDesk(client);
    },
  });
  const t = ticket.data;
  useDocumentTitle(t ? `${t.number} ${t.subject}` : undefined);
  if (ticket.isPending) return <PageLoader />;
  if (!t) return <ErrorNote onRetry={() => void ticket.refetch()}>We could not open this ticket.</ErrorNote>;
  const finished = t.status === 'resolved' || t.status === 'closed';
  const may = (action: string) => can(user!.role, action) && !t.merged_into;
  return (
    <>
      <Link to="/tickets" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Tickets
      </Link>
      <PageHeader
        title={t.subject}
        intro={
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-semibold tabular-nums">{t.number}</span>
            <Badge tone={TICKET_STATUS[t.status].tone}>{t.status_label}</Badge>
            <span>
              {CHANNELS[t.channel].label}, opened {formatTime(t.created_at)}
            </span>
          </span>
        }
        actions={
          may('tickets.update') &&
          (finished ? (
            <Button variant="secondary" disabled={update.isPending} onClick={() => update.mutate({ status: 'open' })}>
              Reopen
            </Button>
          ) : (
            <Button disabled={update.isPending} onClick={() => update.mutate({ status: 'resolved' })}>
              <Icon name="check" className="h-4 w-4" /> Resolve
            </Button>
          ))
        }
      />
      {t.merged_into && (
        <p className="mb-4 rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          Merged into{' '}
          <Link to={`/tickets/${t.merged_into.id}`} className="font-semibold underline">
            {t.merged_into.number}
          </Link>
          . Its messages are there.
        </p>
      )}
      {update.isError && (
        <div className="mb-4">
          <ErrorNote>{problemText(update.error)}</ErrorNote>
        </div>
      )}
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Messages conversation={t.conversation} />
          {t.status === 'closed' && !t.merged_into && <p className="text-sm text-muted">This ticket is closed. Reopen it to answer.</p>}
          {may('tickets.reply') && t.status !== 'closed' && (
            <Card>
              <Composer key={t.id} base={`/tickets/${t.id}`} conversation={t.conversation} />
            </Card>
          )}
          {!t.merged_into && <AssistPanel conversation={t.conversation.id} mayReply={may('tickets.reply') && t.status !== 'closed'} />}
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-1">
          {!t.merged_into && (
            <Card>
              <h2 className="mb-3 font-display text-lg font-semibold text-ink">Targets</h2>
              <SlaTimers sla={t.sla} since={ticket.dataUpdatedAt} finished={finished} />
            </Card>
          )}
          <Card>
            <h2 className="mb-3 font-display text-lg font-semibold text-ink">Details</h2>
            <Properties t={t} busy={update.isPending} change={may('tickets.update') ? update.mutate : null} />
          </Card>
          {t.survey && (
            <Card>
              <h2 className="font-display text-lg font-semibold text-ink">Customer rating</h2>
              <p className="mt-2 text-2xl font-semibold text-ink">{t.survey.rating} / 5</p>
              {t.survey.comment && <p className="mt-1 break-words text-sm text-ink-soft">“{t.survey.comment}”</p>}
            </Card>
          )}
          {!t.merged_into && <TriageCard conversation={t.conversation.id} mayMerge={may('tickets.merge') && !finished} />}
          {finished && may('kb.suggest') && <SuggestArticle ticket={t.id} />}
          <Card>
            <CustomerCard c={t.conversation} />
          </Card>
          <OtherTickets t={t} mayMerge={may('tickets.merge') && !finished} />
        </div>
      </div>
    </>
  );
}
