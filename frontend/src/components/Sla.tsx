import { advance, duration, nextTarget, usePassed } from '@/lib/sla';
import type { Sla, Target, TargetState } from '@/lib/types';
import { Icon } from './Icon';
import { Badge, type Tone } from './ui';

const TONE: Record<TargetState, Tone> = { ok: 'neutral', soon: 'warning', breached: 'danger', met: 'success' };

function words(state: TargetState, left: number, paused: boolean): string {
  if (state === 'met') return 'Met';
  if (state === 'breached') return `Breached, ${duration(left)} late`;
  if (paused) return `Paused, ${duration(left)} left`;
  return state === 'soon' ? `Breaching soon, ${duration(left)} left` : `${duration(left)} left`;
}

/** One line for lists: the next deadline of a ticket. `since` is when the data arrived (dataUpdatedAt). */
export function SlaBadge({ sla, since }: { sla: Sla; since: number }) {
  const passed = usePassed(sla.running, since, 10_000);
  const { left, state } = advance(nextTarget(sla), passed);
  const label = sla.next === 'first_response' ? 'First answer' : 'Solution';
  return (
    <Badge tone={sla.paused && state !== 'breached' ? 'neutral' : TONE[state]}>
      <Icon name="clock" className="mr-1 h-3.5 w-3.5" />
      <span className="sr-only">{label}: </span>
      {words(state, left, sla.paused)}
    </Badge>
  );
}

function Timer({ label, target, sla, passed }: { label: string; target: Target; sla: Sla; passed: number }) {
  const { left, state } = advance(target, passed);
  const used = Math.min(100, Math.max(0, 100 - (100 * left) / target.target));
  const bar = { ok: 'bg-primary', soon: 'bg-highlight', breached: 'bg-danger', met: 'bg-success' }[state];
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="text-sm font-medium text-ink">{label}</h3>
        <p className="text-xs text-muted">target {duration(target.target)}</p>
      </div>
      <div className="mt-1">
        <Badge tone={sla.paused && state !== 'breached' && state !== 'met' ? 'neutral' : TONE[state]}>
          <span className="tabular-nums" data-testid={`timer-${label === 'First answer' ? 'first' : 'resolution'}`}>
            {words(state, left, sla.paused)}
          </span>
        </Badge>
        <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-ink/10" aria-hidden="true">
          <span className={`block h-full rounded-full ${bar}`} style={{ width: `${used}%` }} />
        </span>
      </div>
    </div>
  );
}

/** Both clocks of a ticket, counting every second while the desk is open. */
export function SlaTimers({ sla, since, finished = false }: { sla: Sla; since: number; finished?: boolean }) {
  const passed = usePassed(sla.running, since);
  return (
    <div>
      <div className="flex flex-col gap-4">
        {sla.first_response && <Timer label="First answer" target={sla.first_response} sla={sla} passed={passed} />}
        <Timer label="Solution" target={sla.resolution} sla={sla} passed={passed} />
      </div>
      {!sla.running && !finished && (
        <p className="mt-3 text-xs text-muted">
          {sla.paused ? 'The clock waits while the customer has the next move.' : 'The clock stands still outside opening hours.'}
        </p>
      )}
    </div>
  );
}
