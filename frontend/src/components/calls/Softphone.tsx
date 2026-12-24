import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Icon } from '@/components/Icon';
import { Badge, Button, ErrorNote, TextField } from '@/components/ui';
import { problemText } from '@/lib/api';
import { clock, onOpenSoftphone, STATES, useCounting, usePhone, usePhoneAction } from '@/lib/calls';
import { CallPanel } from './CallPanel';
import { SavedNote, WrapUpClock, WrapUpForm, type SavedTicket } from './WrapUp';

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'];

/** Type or tap a number. The call that follows is simulated. */
function Dialpad() {
  const act = usePhoneAction();
  const [number, setNumber] = useState('');
  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        act.mutate({ path: '/dial', body: { number } });
      }}
    >
      {act.isError && <ErrorNote>{problemText(act.error)}</ErrorNote>}
      <TextField label="Number to call" type="tel" autoComplete="off" value={number} onChange={(e) => setNumber(e.target.value)} />
      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Keypad">
        {KEYS.map((key) => (
          <button
            key={key}
            type="button"
            className="press glass-pill min-h-11 rounded-xl text-lg font-semibold text-ink"
            onClick={() => setNumber((n) => n + key)}
          >
            {key}
          </button>
        ))}
      </div>
      <div className="flex gap-2">
        <Button type="submit" className="flex-1" disabled={act.isPending || !number.trim()}>
          <Icon name="phone" className="h-4 w-4" /> Call
        </Button>
        <Button variant="ghost" disabled={!number} aria-label="Delete the last digit" onClick={() => setNumber((n) => n.slice(0, -1))}>
          <Icon name="chevronLeft" className="h-4 w-4" />
        </Button>
      </div>
    </form>
  );
}

/** The browser phone: a button in the corner that opens by itself when a call comes in. All calls are
 * simulated. On the sales calling page the call of a lead is shown in the page instead. */
export function Softphone() {
  const phone = usePhone();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState<SavedTicket | undefined>();
  const button = useRef<HTMLButtonElement>(null);
  const data = phone.data;
  const { call, to_wrap_up: ended } = data ?? {};
  const wanted = call?.id ?? ended?.id;
  const inPage = pathname === '/calling' && Boolean(call?.attempt || ended?.attempt);
  const talk = useCounting(call?.talk_seconds ?? 0, phone.dataUpdatedAt);

  useEffect(() => onOpenSoftphone(() => setOpen(true)), []);
  // A new call, or one that has to be wrapped up, opens the panel once; it can be closed again.
  useEffect(() => {
    if (wanted) setOpen(true);
  }, [wanted]);
  useEffect(() => {
    if (call) setSaved(undefined);
  }, [call]);
  if (!data) return null;

  const ringing = call?.status === 'ringing' || (data.consulted && !call?.consult?.joined);
  const show = open && !inPage;
  const label = ringing ? 'Incoming call' : call ? `On a call, ${clock(talk)}` : 'Phone';
  return (
    <>
      {ringing && (
        <p role="alert" className="sr-only">
          Incoming call from {call?.name || 'a new caller'}
        </p>
      )}
      {!show && !inPage && (
        <button
          ref={button}
          type="button"
          onClick={() => setOpen(true)}
          aria-label={label}
          className={`press fixed bottom-20 right-4 z-30 inline-flex min-h-12 min-w-12 items-center justify-center gap-2 rounded-full px-4 text-sm font-semibold shadow-lift ${
            call ? 'bg-success-soft text-success' : 'glass-strong text-ink'
          }`}
        >
          <Icon name="phone" className="h-5 w-5" /> <span className={call ? '' : 'max-sm:hidden'}>{label}</span>
        </button>
      )}
      {show && (
        <section
          aria-label="Phone"
          className="fixed inset-x-0 border border-ink/15 bg-surface bottom-0 z-[35] flex max-h-[85dvh] flex-col rounded-t-xl2 shadow-lift sm:inset-x-auto sm:bottom-20 sm:right-4 sm:max-h-[calc(100dvh-7rem)] sm:w-96 sm:rounded-xl2"
        >
          <header className="flex items-center gap-2 border-b border-ink/10 px-4 py-2">
            <h2 className="font-display text-base font-semibold text-ink">Phone</h2>
            <Badge>Simulated</Badge>
            <span className="ml-auto text-xs text-muted">{STATES[data.state].label}</span>
            <button
              type="button"
              aria-label="Close the phone"
              className="icon-btn"
              onClick={() => {
                setOpen(false);
                setTimeout(() => button.current?.focus());
              }}
            >
              <Icon name="chevronDown" />
            </button>
          </header>
          <div className="flex flex-col gap-4 overflow-y-auto p-4">
            {call && <CallPanel key={call.id} phone={data} since={phone.dataUpdatedAt} />}
            {!call && <WrapUpClock phone={data} since={phone.dataUpdatedAt} />}
            {!call && ended?.attempt && (
              <p className="text-sm text-ink-soft">
                Your call with {ended.name} is over.{' '}
                <Link to="/calling" className="font-semibold text-primary-strong underline">
                  Save its outcome
                </Link>
              </p>
            )}
            {!call && ended && !ended.attempt && <WrapUpForm key={ended.id} call={ended} phone={data} onSaved={setSaved} />}
            {!call && !ended && (
              <>
                {saved !== undefined && <SavedNote ticket={saved} />}
                {(data.state === 'break' || data.state === 'offline') && (
                  <p className="text-sm text-ink-soft">You get no calls now. Set your state to Available to take some.</p>
                )}
                {data.state === 'available' && <p className="text-sm text-ink-soft">Waiting for a call.</p>}
                {data.state !== 'wrap_up' && <Dialpad />}
              </>
            )}
          </div>
        </section>
      )}
    </>
  );
}
