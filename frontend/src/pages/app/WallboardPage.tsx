import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { SimulateDialog, SimulatedCallers } from '@/components/calls/Simulator';
import { Icon } from '@/components/Icon';
import { Badge, Button, Card, DataTable, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { clock, STATES, useCounting, useSimulator, type State, type Wallboard } from '@/lib/calls';
import { useDocumentTitle } from '@/lib/hooks';

function Tile({ label, value, note, bad }: { label: string; value: string | number; note?: string; bad?: boolean }) {
  return (
    <div className={`glass h-full rounded-xl2 p-4 ${bad ? 'border-danger/50' : ''}`}>
      <dt className="text-sm text-muted">{label}</dt>
      <dd>
        <span className={`font-display text-3xl font-semibold tabular-nums ${bad ? 'text-danger' : 'text-ink'}`}>{value}</span>
        {note && <span className="mt-1 block text-xs text-muted">{note}</span>}
      </dd>
    </div>
  );
}

const Since = ({ seconds, at }: { seconds: number; at: number }) => <>{clock(useCounting(seconds, at))}</>;
const percent = (value: number | null) => (value === null ? '–' : `${value}%`);

function Board({ w, since }: { w: Wallboard; since: number }) {
  const longest = useCounting(w.longest_wait, since);
  const level = w.service_level;
  return (
    <div className="flex flex-col gap-6">
      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-3" aria-label="Now and today">
        <Tile
          label="Calls waiting"
          value={w.waiting}
          bad={w.waiting > 0 && !w.states.available}
          note={w.open ? undefined : 'The desk is closed now'}
        />
        <Tile label="Longest wait" value={w.waiting ? clock(longest) : '0:00'} />
        <Tile label="Service level" value={percent(level.percent)} note={`Answered within ${level.seconds} seconds, today`} />
        <Tile label="Abandoned" value={percent(level.abandoned_percent)} note={`${level.abandoned} today`} />
        <Tile label="Calls today" value={w.calls_today} />
        <Tile
          label="Callbacks waiting"
          value={w.callbacks_open}
          note={w.callbacks_late ? `${w.callbacks_late} late` : undefined}
          bad={w.callbacks_late > 0}
        />
      </dl>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">People by state</h2>
        <ul className="mt-3 flex flex-wrap gap-2" aria-label="People by state">
          {(Object.keys(STATES) as State[]).map((s) => (
            <li key={s} className="inline-flex items-center gap-2 rounded-full border border-ink/10 px-3 py-1.5 text-sm text-ink">
              <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${STATES[s].dot}`} />
              {STATES[s].label} <strong className="tabular-nums">{w.states[s]}</strong>
            </li>
          ))}
        </ul>
      </Card>
      <DataTable
        caption="People"
        rows={w.agents}
        columns={[
          { label: 'Name', cell: (a) => <span className="font-semibold text-ink">{a.name}</span> },
          {
            label: 'State',
            cell: (a) => <Badge tone={a.ringing ? 'warning' : STATES[a.state].tone}>{a.ringing ? 'Ringing' : STATES[a.state].label}</Badge>,
          },
          {
            label: 'For',
            className: 'tabular-nums',
            cell: (a) => (a.seconds === null ? 'Not seen yet' : <Since seconds={a.seconds} at={since} />),
          },
          { label: 'Teams', cell: (a) => a.teams.join(', ') || 'None' },
        ]}
      />
      <DataTable
        caption="Teams today"
        rows={w.teams}
        columns={[
          { label: 'Team', cell: (t) => <span className="font-semibold text-ink">{t.name}</span> },
          { label: 'Waiting now', className: 'tabular-nums', cell: (t) => t.waiting },
          { label: 'Calls today', className: 'tabular-nums', cell: (t) => t.total },
          { label: 'Answered', className: 'tabular-nums', cell: (t) => t.answered },
          { label: 'Abandoned or missed', className: 'tabular-nums', cell: (t) => t.lost },
        ]}
      />
    </div>
  );
}

export function WallboardPage() {
  useDocumentTitle('Wallboard');
  const board = useQuery({ queryKey: ['wallboard'], queryFn: () => api<Wallboard>('/phone/wallboard'), refetchInterval: 5_000 });
  const line = useSimulator();
  const [open, setOpen] = useState(false);
  return (
    <>
      <PageHeader
        title="Wallboard"
        intro="The call centre as it is now. All calls are simulated."
        actions={
          <Button disabled={!line.data} onClick={() => setOpen(true)}>
            <Icon name="phone" className="h-4 w-4" /> Simulate incoming call
          </Button>
        }
      />
      {line.data && (
        <div className="mb-6 empty:hidden">
          <SimulatedCallers line={line.data} since={line.dataUpdatedAt} />
        </div>
      )}
      {board.isPending && <PageLoader />}
      {board.isError && <ErrorNote onRetry={() => void board.refetch()}>We could not load the wallboard.</ErrorNote>}
      {board.data && <Board w={board.data} since={board.dataUpdatedAt} />}
      {open && line.data && <SimulateDialog line={line.data} onClose={() => setOpen(false)} />}
    </>
  );
}
