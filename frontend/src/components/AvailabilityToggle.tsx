import { useAuth } from '@/auth/AuthContext';
import { problemText } from '@/lib/api';
import { CHOSEN, clock, STATES, useCounting, usePhone, usePhoneAction, type State } from '@/lib/calls';
import { can } from '@/lib/policy';

/** My state, and since when. Only available people get calls, and tickets that are assigned in turn. */
export function AvailabilityToggle() {
  const { user } = useAuth();
  const mayUse = can(user?.role ?? null, 'phone.use');
  const phone = usePhone(mayUse);
  const change = usePhoneAction();
  const seconds = useCounting(phone.data?.seconds ?? 0, phone.dataUpdatedAt);
  if (!mayUse || !phone.data) return null;
  const { state } = phone.data;
  return (
    <span className="glass-pill inline-flex min-h-10 items-center gap-2 whitespace-nowrap rounded-full pl-3 pr-1 text-sm font-semibold text-ink">
      <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-full ${STATES[state].dot}`} />
      <select
        aria-label="My state"
        value={state}
        disabled={change.isPending}
        title={change.isError ? problemText(change.error) : 'Only available people get calls and new tickets'}
        onChange={(e) => change.mutate({ path: '/state', method: 'PUT', body: { state: e.target.value } })}
        className="min-h-10 cursor-pointer rounded-full bg-transparent pr-1 font-semibold text-ink focus:outline-none focus:ring-2 focus:ring-primary/40"
      >
        {(CHOSEN.includes(state) ? CHOSEN : [state, ...CHOSEN]).map((key: State) => (
          <option key={key} value={key} disabled={!CHOSEN.includes(key)} className="bg-surface text-ink">
            {STATES[key].label}
          </option>
        ))}
      </select>
      {phone.data.seconds !== null && (
        <span className="pr-2 text-xs font-medium tabular-nums text-muted" aria-hidden="true">
          {clock(seconds)}
        </span>
      )}
    </span>
  );
}
