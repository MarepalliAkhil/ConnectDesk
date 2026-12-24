import { useDeferredValue, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { CallButton } from '@/components/calls/CallButton';
import { SampleTranscript } from '@/components/calls/WrapUp';
import { Dialog } from '@/components/Dialog';
import { SearchBox } from '@/components/SearchBox';
import { LinkTabs } from '@/components/Tabs';
import {
  Badge,
  Button,
  Card,
  DataTable,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  Pager,
  SelectField,
  type Tone,
} from '@/components/ui';
import { api, problemText, qs } from '@/lib/api';
import { CALL_STATUS, clock, refreshCalls, RESULTS, type Call, type Callback, type CallDetail } from '@/lib/calls';
import { useFilters, useTeams } from '@/lib/desk';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { duration, usePassed } from '@/lib/sla';
import type { Paginated } from '@/lib/types';

const tone = (c: Call): Tone =>
  c.status !== 'ended'
    ? 'info'
    : c.result === 'answered'
      ? 'success'
      : c.result === 'abandoned' || c.result === 'missed'
        ? 'danger'
        : 'neutral';
const who = (c: Call) => c.name || 'New caller';

function CallDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const call = useQuery({ queryKey: ['calls', 'one', id], queryFn: () => api<CallDetail>(`/phone/calls/${id}`) });
  const c = call.data;
  const facts: [string, string | undefined | false | null][] = c
    ? [
        ['Number', c.number],
        ['Result', c.result_label || CALL_STATUS[c.status]],
        ['Team', c.team?.name],
        ['Handled by', c.agent?.name],
        ['Keys pressed', c.ivr_path.map((s) => `${s.digit} (${s.label})`).join(', ')],
        ['Waited', c.direction === 'incoming' && c.wait_seconds !== null && clock(c.wait_seconds)],
        ['Talked', c.talk_seconds ? clock(c.talk_seconds) : ''],
        [
          'Transfers',
          c.transfers
            .filter((t) => t.done)
            .map((t) => `${t.from} to ${t.to} (${t.kind})`)
            .join(', '),
        ],
        ['Disposition', c.disposition_label],
        ['Notes', c.notes],
      ]
    : [];
  return (
    <Dialog
      title={c ? `Call with ${who(c)}` : 'Call'}
      description={c ? `Simulated, ${formatTime(c.created_at)}` : undefined}
      onClose={onClose}
    >
      {call.isPending && <PageLoader />}
      {call.isError && <ErrorNote onRetry={() => void call.refetch()}>We could not load this call.</ErrorNote>}
      {c && (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
            {facts
              .filter(([, value]) => value)
              .map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-muted">{label}</dt>
                  <dd className="whitespace-pre-line break-words text-ink">{value}</dd>
                </div>
              ))}
          </dl>
          <SampleTranscript lines={c.sample_transcript} />
          <div className="flex flex-wrap gap-4 text-sm font-semibold">
            {c.contact && (
              <Link to={`/contacts/${c.contact.id}`} className="text-primary-strong underline">
                Open contact
              </Link>
            )}
            {c.conversation && (
              <Link to={`/inbox/${c.conversation}`} className="text-primary-strong underline">
                Open in the inbox
              </Link>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}

function History() {
  const { user } = useAuth();
  const { get, set, search, page } = useFilters();
  const teams = useTeams();
  const query = useDeferredValue(search);
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ['calls', query],
    queryFn: () => api<Paginated<Call>>(`/phone/calls${query ? `?${query}` : ''}`),
    placeholderData: (previous) => previous,
    refetchInterval: 30_000,
  });
  return (
    <>
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchBox label="Name or whole number" value={get('q')} onSearch={(q) => set({ q })} />
        <SelectField label="Direction" value={get('direction')} onChange={(e) => set({ direction: e.target.value })}>
          <option value="">Both</option>
          <option value="incoming">Incoming</option>
          <option value="outgoing">Outgoing</option>
        </SelectField>
        <SelectField label="Result" value={get('result')} onChange={(e) => set({ result: e.target.value })}>
          <option value="">Any</option>
          {Object.entries(RESULTS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Team" value={get('team')} onChange={(e) => set({ team: e.target.value })}>
          <option value="">Any</option>
          {teams.data?.results.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the calls.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <EmptyState title="No calls here">
          {can(user!.role, 'simulator.use') ? 'Simulate an incoming call on the wallboard to see one.' : 'Calls of your teams appear here.'}
        </EmptyState>
      )}
      {Boolean(list.data?.results.length) && (
        <DataTable
          caption="Calls"
          rows={list.data!.results}
          columns={[
            {
              label: 'Who',
              cell: (c) => (
                <button
                  type="button"
                  className="min-h-11 text-left font-semibold text-primary-strong underline"
                  onClick={() => setOpen(c.id)}
                >
                  {who(c)}
                  <span className="block text-xs font-normal tabular-nums text-muted">{c.number}</span>
                </button>
              ),
            },
            { label: 'When', cell: (c) => <span className="whitespace-nowrap">{formatTime(c.created_at)}</span> },
            { label: 'Direction', cell: (c) => (c.direction === 'incoming' ? 'Incoming' : 'Outgoing') },
            { label: 'Result', cell: (c) => <Badge tone={tone(c)}>{c.status === 'ended' ? c.result_label : CALL_STATUS[c.status]}</Badge> },
            { label: 'Team', cell: (c) => c.team?.name },
            { label: 'Handled by', cell: (c) => c.agent?.name },
            { label: 'Talked', className: 'tabular-nums', cell: (c) => (c.talk_seconds ? clock(c.talk_seconds) : '') },
          ]}
        />
      )}
      {list.data && (
        <Pager
          page={page}
          hasNext={Boolean(list.data.next)}
          hasPrevious={Boolean(list.data.previous)}
          onChange={(n) => set({ page: String(n) })}
        />
      )}
      {open && <CallDialog id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function CallbackTimer({ row, since }: { row: Callback; since: number }) {
  const left = row.timer.left - usePassed(row.timer.running, since, 10_000);
  const state = left < 0 ? 'breached' : row.timer.state;
  return (
    <Badge tone={state === 'breached' ? 'danger' : state === 'soon' ? 'warning' : 'neutral'}>
      {left < 0 ? `Late by ${duration(left)}` : `${duration(left)} left`}
    </Badge>
  );
}

function CallbackRow({ row, since }: { row: Callback; since: number }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const change = useMutation({
    mutationFn: (body: object) => api(`/phone/callbacks/${row.id}`, { method: 'PATCH', body }),
    onSuccess: () => refreshCalls(client),
  });
  const name = row.contact?.name ?? 'New caller';
  const mine = row.assignee?.id === user!.id;
  return (
    <li>
      <Card as="div" className="flex h-full flex-col gap-3 !p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            {row.contact ? (
              <Link to={`/contacts/${row.contact.id}`} className="font-semibold text-primary-strong underline">
                {name}
              </Link>
            ) : (
              <span className="font-semibold text-ink">{name}</span>
            )}
            <span className="block text-sm tabular-nums text-ink-soft">{row.number}</span>
          </div>
          {row.status === 'open' && <CallbackTimer row={row} since={since} />}
        </div>
        <p className="text-sm text-ink-soft">
          {row.reason_label}
          {row.times > 1 && `, ${row.times} times`}. {row.team.name}. {formatTime(row.created_at)}.{' '}
          {row.assignee && <strong className="text-ink">{mine ? 'Yours.' : `Taken by ${row.assignee.name}.`}</strong>}
        </p>
        {row.note && <p className="break-words text-sm text-ink-soft">{row.note}</p>}
        {change.isError && <ErrorNote>{problemText(change.error)}</ErrorNote>}
        {row.status === 'open' && can(user!.role, 'callbacks.update') && (
          <div className="mt-auto flex flex-wrap gap-2">
            <CallButton target={{ callback: row.id }} name={name} label="Call back" variant="primary" />
            <Button
              variant="secondary"
              disabled={change.isPending}
              aria-label={`${mine ? 'Give back' : 'Take'} ${name}`}
              onClick={() => change.mutate({ mine: !mine })}
            >
              {mine ? 'Give back' : 'Take it'}
            </Button>
            <Button
              variant="ghost"
              disabled={change.isPending}
              aria-label={`Mark ${name} as done`}
              onClick={() => change.mutate({ status: 'done' })}
            >
              Done
            </Button>
          </div>
        )}
      </Card>
    </li>
  );
}

function Callbacks() {
  const { get, set, page } = useFilters();
  const done = get('status') === 'done';
  const list = useQuery({
    queryKey: ['callbacks', done, page],
    queryFn: () => api<Paginated<Callback>>(`/phone/callbacks${qs({ status: done ? 'done' : '', page })}`),
    refetchInterval: 30_000,
  });
  return (
    <>
      <div className="mb-4 max-w-xs">
        <SelectField label="Show" value={done ? 'done' : ''} onChange={(e) => set({ status: e.target.value })}>
          <option value="">Waiting for a call</option>
          <option value="done">Finished</option>
        </SelectField>
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the callbacks.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <EmptyState title={done ? 'Nothing finished yet' : 'Nobody waits for a call'}>
          Missed, abandoned and after-hours callers are put here by themselves.
        </EmptyState>
      )}
      <ul className="grid gap-3 md:grid-cols-2" aria-label="Callbacks">
        {list.data?.results.map((row) => (
          <CallbackRow key={row.id} row={row} since={list.dataUpdatedAt} />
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

export function CallsPage() {
  useDocumentTitle('Calls');
  const callbacks = useFilters().get('tab') === 'callbacks';
  return (
    <>
      <PageHeader title="Calls" intro="All calls are simulated. No phone rings outside this app." />
      <LinkTabs
        label="Calls or callbacks"
        tabs={[
          { to: '/calls', label: 'History', on: !callbacks },
          { to: '/calls?tab=callbacks', label: 'Callbacks', on: callbacks },
        ]}
      />
      {callbacks ? <Callbacks /> : <History />}
    </>
  );
}
