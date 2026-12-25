import { useDeferredValue, useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { LogCallDialog, NewTicketDialog, ReceiveEmailDialog } from '@/components/DeskForms';
import { Icon } from '@/components/Icon';
import { CustomerCard } from '@/components/CustomerCard';
import { AssistPanel } from '@/components/deskai/AssistPanel';
import { SavedViews } from '@/components/deskai/SavedViews';
import { TriageCard } from '@/components/deskai/TriageCard';
import { SearchBox } from '@/components/SearchBox';
import { SlaBadge } from '@/components/Sla';
import { Composer, Messages } from '@/components/Thread';
import {
  Badge,
  Button,
  buttonClass,
  Card,
  CheckboxField,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  Pager,
  SelectField,
  TextField,
} from '@/components/ui';
import { api, problemText } from '@/lib/api';
import { assignableIn, CHANNELS, CONVERSATION_STATUS, PRIORITIES, splitTags, TICKET_STATUS, useFilters, useTeams } from '@/lib/desk';
import { formatTime } from '@/lib/format';
import { useDocumentTitle, useMediaQuery } from '@/lib/hooks';
import { refreshDesk } from '@/lib/live';
import { can } from '@/lib/policy';
import type { Conversation, ConversationDetail, Paginated } from '@/lib/types';

type InboxData = Paginated<Conversation> & { views: Record<'mine' | 'unassigned' | 'breaching', number> };

const VIEWS = [
  { key: '', label: 'All' },
  { key: 'mine', label: 'My open' },
  { key: 'unassigned', label: 'Unassigned' },
  { key: 'breaching', label: 'Breaching soon' },
] as const;
const FILTERS = ['channel', 'status', 'assignee', 'team', 'tag', 'priority', 'unread'] as const;

function Filters({ compact }: { compact: boolean }) {
  const { get, set } = useFilters();
  const teams = useTeams();
  const [open, setOpen] = useState(false);
  const active = FILTERS.filter((f) => get(f)).length;
  const field = (name: string) => ({ value: get(name), onChange: (e: { target: { value: string } }) => set({ [name]: e.target.value }) });
  const any = <option value="">Any</option>;
  return (
    <div className="mb-4 flex flex-col gap-2">
      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <SearchBox label="Search conversations" value={get('q')} onSearch={(q) => set({ q })} />
        </div>
        <Button
          variant="secondary"
          aria-expanded={open}
          aria-controls="inbox-filters"
          onClick={() => setOpen((v) => !v)}
          className="min-h-12"
        >
          Filters{active > 0 && ` (${active})`}
        </Button>
      </div>
      {open && (
        <div id="inbox-filters" className={`glass grid grid-cols-2 gap-3 rounded-xl2 p-4 ${compact ? '' : 'md:grid-cols-4'}`}>
          <SelectField label="Channel" {...field('channel')}>
            {any}
            {Object.entries(CHANNELS).map(([key, c]) => (
              <option key={key} value={key}>
                {c.label}
              </option>
            ))}
          </SelectField>
          <SelectField label="Status" {...field('status')}>
            {any}
            {Object.entries(CONVERSATION_STATUS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </SelectField>
          <SelectField label="Assignee" {...field('assignee')}>
            {any}
            <option value="me">Me</option>
            <option value="none">Nobody</option>
            {teams.data?.people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectField>
          <SelectField label="Team" {...field('team')}>
            {any}
            {teams.data?.results.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </SelectField>
          <SelectField label="Priority" {...field('priority')}>
            {any}
            {Object.entries(PRIORITIES).map(([key, p]) => (
              <option key={key} value={key}>
                {p.label}
              </option>
            ))}
          </SelectField>
          <SearchBox label="Tag" value={get('tag')} onSearch={(tag) => set({ tag })} />
          <CheckboxField
            label="Unread only"
            checked={get('unread') === '1'}
            onChange={(e) => set({ unread: e.target.checked ? '1' : '' })}
          />
          {active > 0 && (
            <Button variant="ghost" onClick={() => set(Object.fromEntries(FILTERS.map((f) => [f, ''])))}>
              Clear filters
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function ConversationRow({ c, since, current, search }: { c: Conversation; since: number; current: boolean; search: string }) {
  const channel = CHANNELS[c.channel];
  return (
    <li>
      <Link
        to={`/inbox/${c.id}${search ? `?${search}` : ''}`}
        aria-current={current ? 'page' : undefined}
        className={`glass block rounded-xl2 px-4 py-3 hover:border-primary ${current ? '!border-primary !bg-primary-soft' : ''}`}
      >
        <span className="flex items-center gap-2 text-sm">
          <Icon name={channel.icon} className="h-4 w-4 shrink-0 text-primary-strong" />
          <span className="sr-only">{channel.label}: </span>
          <span className={`min-w-0 flex-1 truncate text-ink ${c.unread ? 'font-bold' : 'font-medium'}`}>{c.contact.name}</span>
          {c.unread && <Badge tone="info">Unread</Badge>}
          <time dateTime={c.last_message_at} className="shrink-0 text-xs text-muted">
            {formatTime(c.last_message_at).replace(/ \d{4},/, ',')}
          </time>
        </span>
        <span className={`mt-1 block truncate text-sm ${c.unread ? 'font-semibold text-ink' : 'text-ink-soft'}`}>{c.subject}</span>
        <span className="mt-0.5 block truncate text-sm text-muted">{c.preview}</span>
        <span className="mt-2 flex flex-wrap items-center gap-1.5">
          {c.ticket && (
            <Badge tone={TICKET_STATUS[c.ticket.status].tone}>
              {c.ticket.number} · {TICKET_STATUS[c.ticket.status].label}
            </Badge>
          )}
          {!c.ticket && c.status !== 'open' && <Badge>{CONVERSATION_STATUS[c.status]}</Badge>}
          {c.ticket?.sla && c.status !== 'closed' && <SlaBadge sla={c.ticket.sla} since={since} />}
          {(c.priority === 'high' || c.priority === 'urgent') && (
            <Badge tone={PRIORITIES[c.priority].tone}>{PRIORITIES[c.priority].label}</Badge>
          )}
          <span className="text-xs text-muted">{c.assignee ? c.assignee.name : 'Unassigned'}</span>
        </span>
      </Link>
    </li>
  );
}

function ConversationList({ currentId }: { currentId?: string }) {
  const { get, set, search, page } = useFilters();
  const query = useDeferredValue(search);
  const list = useQuery({
    queryKey: ['inbox', query],
    queryFn: () => api<InboxData>(`/inbox${query ? `?${query}` : ''}`),
    placeholderData: (previous) => previous,
    refetchInterval: 30_000,
  });
  const filtered = Boolean(get('q') || get('view') || FILTERS.some((f) => get(f)));
  return (
    <>
      <div role="group" aria-label="Views" className="mb-4 flex flex-wrap gap-2">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            type="button"
            aria-pressed={get('view') === v.key}
            onClick={() => set({ view: v.key })}
            className={`press inline-flex min-h-10 items-center gap-2 rounded-full border px-3 text-sm font-semibold ${
              get('view') === v.key ? 'border-primary bg-primary-soft text-primary-strong' : 'glass-pill text-ink-soft'
            }`}
          >
            {v.label}
            {v.key && list.data && <span className="tabular-nums">{list.data.views[v.key]}</span>}
          </button>
        ))}
      </div>
      <SavedViews />
      <Filters compact={Boolean(currentId)} />
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the inbox.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <EmptyState title={filtered ? 'No conversation matches' : 'Nothing here yet'}>
          {filtered ? 'Try fewer filters or other words.' : 'Emails, chats, forms and calls appear here.'}
        </EmptyState>
      )}
      <ul className="flex flex-col gap-2" aria-label="Conversations">
        {list.data?.results.map((c) => (
          <ConversationRow key={c.id} c={c} since={list.dataUpdatedAt} current={c.id === currentId} search={search} />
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
    </>
  );
}

/** Change status, assignee, team, priority and tags of a conversation that has no ticket (or its tags). */
function Properties({ c, canEdit }: { c: ConversationDetail; canEdit: boolean }) {
  const client = useQueryClient();
  const teams = useTeams();
  const [tags, setTags] = useState(c.tags.join(', '));
  const update = useMutation({
    mutationFn: (body: object) => api<ConversationDetail>(`/inbox/${c.id}`, { method: 'PATCH', body }),
    onSuccess: () => refreshDesk(client),
  });
  const busy = update.isPending;
  if (!canEdit) {
    return (
      <dl className="grid grid-cols-2 gap-3 text-sm">
        {[
          ['Status', CONVERSATION_STATUS[c.status]],
          ['Priority', PRIORITIES[c.priority].label],
          ['Team', c.team.name],
          ['Assignee', c.assignee?.name ?? 'Nobody'],
        ].map(([label, value]) => (
          <div key={label}>
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium text-ink">{value}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      {update.isError && <ErrorNote>{problemText(update.error)}</ErrorNote>}
      {!c.ticket && (
        <SelectField label="Status" value={c.status} disabled={busy} onChange={(e) => update.mutate({ status: e.target.value })}>
          {Object.entries(CONVERSATION_STATUS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
      )}
      <SelectField
        label="Assignee"
        value={c.assignee?.id ?? ''}
        disabled={busy}
        onChange={(e) => update.mutate({ assignee: e.target.value || null })}
      >
        <option value="">Nobody</option>
        {assignableIn(teams.data, c.team.id).map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </SelectField>
      <SelectField label="Team" value={c.team.id} disabled={busy} onChange={(e) => update.mutate({ team: e.target.value })}>
        {(teams.data?.results ?? [c.team]).map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </SelectField>
      <SelectField label="Priority" value={c.priority} disabled={busy} onChange={(e) => update.mutate({ priority: e.target.value })}>
        {Object.entries(PRIORITIES).map(([key, p]) => (
          <option key={key} value={key}>
            {p.label}
          </option>
        ))}
      </SelectField>
      <TextField
        label="Tags"
        hint="Separate them with commas."
        value={tags}
        onChange={(e) => setTags(e.target.value)}
        onBlur={() => splitTags(tags).join() !== c.tags.join() && update.mutate({ tags: splitTags(tags) })}
      />
    </div>
  );
}

function ConversationPane({ id }: { id: string }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { search } = useFilters();
  const [creating, setCreating] = useState(false);
  const detail = useQuery({
    queryKey: ['conversation', id],
    queryFn: () => api<ConversationDetail>(`/inbox/${id}`),
    refetchInterval: 20_000,
  });
  const c = detail.data;
  useDocumentTitle(c?.subject);
  const may = (action: string) => can(user!.role, action);
  const mayUpdate = may('inbox.update');
  // Opening it marks it read, for people who work here (a viewer changes nothing).
  const unread = Boolean(c?.unread);
  useEffect(() => {
    if (!unread || !mayUpdate) return;
    void api(`/inbox/${id}`, { method: 'PATCH', body: { unread: false } })
      .then(() => refreshDesk(client))
      .catch(() => undefined);
  }, [unread, mayUpdate, id, client]);
  if (detail.isPending) return <PageLoader />;
  if (!c) return <ErrorNote onRetry={() => void detail.refetch()}>We could not open this conversation.</ErrorNote>;
  return (
    <>
      <Link
        to={`/inbox${search ? `?${search}` : ''}`}
        className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong lg:hidden"
      >
        <Icon name="chevronLeft" className="h-4 w-4" /> Inbox
      </Link>
      <PageHeader
        title={c.subject}
        intro={`${CHANNELS[c.channel].label} with ${c.contact.name}`}
        actions={
          c.ticket ? (
            <Link to={`/tickets/${c.ticket.id}`} className={buttonClass('secondary')}>
              Open {c.ticket.number}
            </Link>
          ) : (
            may('tickets.create') && !c.merged_into && <Button onClick={() => setCreating(true)}>Create ticket</Button>
          )
        }
      />
      {c.merged_into && (
        <p className="mb-4 rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          Merged into{' '}
          <Link to={`/inbox/${c.merged_into}`} className="font-semibold underline">
            another conversation
          </Link>
          .
        </p>
      )}
      <div className="flex flex-col gap-4">
        <Messages conversation={c} />
        {may('inbox.reply') && !c.merged_into && (
          <Card>
            <Composer key={c.id} base={`/inbox/${c.id}`} conversation={c} />
          </Card>
        )}
        {!c.merged_into && <AssistPanel conversation={c.id} mayReply={may('inbox.reply')} />}
        <div className="grid items-start gap-4 sm:grid-cols-2">
          {!c.merged_into && !c.ticket && <TriageCard conversation={c.id} />}
          <Card>
            <h2 className="mb-3 font-display text-lg font-semibold text-ink">Details</h2>
            <Properties key={`${c.id}-${c.tags.join()}`} c={c} canEdit={mayUpdate && !c.merged_into} />
          </Card>
          <Card>
            <CustomerCard c={c} />
          </Card>
        </div>
      </div>
      {creating && <NewTicketDialog conversation={c} onClose={() => setCreating(false)} onDone={(t) => navigate(`/tickets/${t.id}`)} />}
    </>
  );
}

/** /inbox is the list; /inbox/:id shows the conversation, beside the list where there is room. */
export function InboxPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<'email' | 'call' | null>(null);
  const beside = useMediaQuery('(min-width: 1280px)');
  useDocumentTitle(id ? undefined : 'Inbox');
  const may = (action: string) => can(user!.role, action);

  if (id) {
    return (
      <div className={beside ? 'grid grid-cols-[21rem_minmax(0,1fr)] items-start gap-6' : ''}>
        {beside && (
          <section aria-label="Inbox">
            <ConversationList currentId={id} />
          </section>
        )}
        <div className="min-w-0">
          <ConversationPane key={id} id={id} />
        </div>
      </div>
    );
  }
  return (
    <>
      <PageHeader
        title="Inbox"
        intro="Every conversation with your customers, whatever the channel."
        actions={
          <>
            {may('inbox.receive_email') && (
              <Button variant="secondary" onClick={() => setDialog('email')}>
                <Icon name="mail" className="h-4 w-4" /> Simulate an email
              </Button>
            )}
            {may('calls.log') && (
              <Button variant="secondary" onClick={() => setDialog('call')}>
                <Icon name="phone" className="h-4 w-4" /> Log a call
              </Button>
            )}
          </>
        }
      />
      <ConversationList />
      {dialog === 'email' && <ReceiveEmailDialog onClose={() => setDialog(null)} onDone={(cid) => navigate(`/inbox/${cid}`)} />}
      {dialog === 'call' && <LogCallDialog onClose={() => setDialog(null)} />}
    </>
  );
}
