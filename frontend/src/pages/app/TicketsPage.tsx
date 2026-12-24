import { useDeferredValue, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { NewTicketDialog } from '@/components/DeskForms';
import { Icon } from '@/components/Icon';
import { SearchBox } from '@/components/SearchBox';
import { SlaBadge } from '@/components/Sla';
import { Badge, Button, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, SelectField } from '@/components/ui';
import { api } from '@/lib/api';
import { PRIORITIES, TICKET_STATUS, useFilters, useTeams } from '@/lib/desk';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import type { Paginated, Ticket } from '@/lib/types';

const VIEWS: Record<string, string> = {
  '': 'All tickets',
  open: 'Every open ticket',
  mine: 'My open tickets',
  unassigned: 'Unassigned',
  breaching: 'Breaching soon',
  breached: 'Past their target',
};

export function TicketsPage() {
  useDocumentTitle('Tickets');
  const { user } = useAuth();
  const navigate = useNavigate();
  const teams = useTeams();
  const { get, set, search, page } = useFilters();
  const [creating, setCreating] = useState(false);
  const query = useDeferredValue(search);
  const list = useQuery({
    queryKey: ['tickets', query],
    queryFn: () => api<Paginated<Ticket>>(`/tickets${query ? `?${query}` : ''}`),
    placeholderData: (previous) => previous,
    refetchInterval: 30_000,
  });
  const field = (name: string) => ({ value: get(name), onChange: (e: { target: { value: string } }) => set({ [name]: e.target.value }) });
  return (
    <>
      <PageHeader
        title="Tickets"
        intro="Questions and problems with a number, an owner and a deadline."
        actions={
          can(user!.role, 'tickets.create') && (
            <Button onClick={() => setCreating(true)}>
              <Icon name="plus" className="h-4 w-4" /> New ticket
            </Button>
          )
        }
      />
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <div className="col-span-2 lg:col-span-1">
          <SearchBox label="Search tickets" value={get('q')} onSearch={(q) => set({ q })} />
        </div>
        <SelectField label="View" {...field('view')}>
          {Object.entries(VIEWS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Status" {...field('status')}>
          <option value="">Any</option>
          {Object.entries(TICKET_STATUS).map(([key, s]) => (
            <option key={key} value={key}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Priority" {...field('priority')}>
          <option value="">Any</option>
          {Object.entries(PRIORITIES).map(([key, p]) => (
            <option key={key} value={key}>
              {p.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Team" {...field('team')}>
          <option value="">Any</option>
          {teams.data?.results.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the tickets.</ErrorNote>}
      {list.data?.results.length === 0 && <EmptyState title="No ticket here">Try another view or fewer filters.</EmptyState>}
      <ul className="flex flex-col gap-2" aria-label="Tickets">
        {list.data?.results.map((t) => (
          <li key={t.id}>
            <Link
              to={`/tickets/${t.id}`}
              className="glass grid gap-x-4 gap-y-2 rounded-xl2 px-4 py-3 hover:border-primary md:grid-cols-[minmax(0,1fr)_auto] md:items-center"
            >
              <span className="min-w-0">
                <span className="block break-words font-semibold text-ink">
                  <span className="tabular-nums text-muted">{t.number}</span> {t.subject}
                </span>
                <span className="mt-0.5 block text-sm text-ink-soft">
                  {t.contact.name} · {t.team.name} · {t.assignee?.name ?? 'Unassigned'} · {formatDate(t.created_at)}
                </span>
              </span>
              <span className="flex flex-wrap items-center gap-1.5 md:justify-end">
                {(t.priority === 'high' || t.priority === 'urgent') && (
                  <Badge tone={PRIORITIES[t.priority].tone}>{PRIORITIES[t.priority].label}</Badge>
                )}
                <Badge tone={TICKET_STATUS[t.status].tone}>{t.merged_into ? `Merged into ${t.merged_into.number}` : t.status_label}</Badge>
                {!t.merged_into && t.status !== 'closed' && t.status !== 'resolved' && <SlaBadge sla={t.sla} since={list.dataUpdatedAt} />}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {list.data && (
        <Pager
          page={page}
          hasNext={Boolean(list.data.next)}
          hasPrevious={Boolean(list.data.previous)}
          onChange={(n) => set({ page: String(n) })}
        />
      )}
      {creating && <NewTicketDialog onClose={() => setCreating(false)} onDone={(t) => navigate(`/tickets/${t.id}`)} />}
    </>
  );
}
