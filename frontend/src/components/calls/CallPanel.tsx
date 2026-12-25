import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Icon } from '@/components/Icon';
import { Badge, Button, Chip, ErrorNote, SelectField } from '@/components/ui';
import { api, problemText } from '@/lib/api';
import { clock, useCounting, usePhoneAction, type CallDetail, type Phone } from '@/lib/calls';
import { useTeams } from '@/lib/desk';
import { CallAssistBox } from '../deskai/CallAssist';

/** Who is on the line: the contact's card, or a stranger. */
export function CallerCard({ call }: { call: CallDetail }) {
  const { card } = call;
  if (!card)
    return <p className="text-sm text-ink-soft">{call.attempt ? 'A lead, not a customer yet.' : 'New caller: nobody has this number.'}</p>;
  return (
    <div className="rounded-xl border border-ink/10 px-3 py-2 text-sm">
      <Link to={`/contacts/${card.id}`} className="font-semibold text-primary-strong underline">
        {card.name}
      </Link>
      <p className="text-ink-soft">{[card.company, card.language && `speaks ${card.language}`].filter(Boolean).join(', ')}</p>
      {card.tags.length > 0 && (
        <ul className="mt-1 flex flex-wrap gap-1" aria-label="Contact tags">
          {card.tags.map((t) => (
            <li key={t}>
              <Chip>{t}</Chip>
            </li>
          ))}
        </ul>
      )}
      {card.notes && <p className="mt-1 line-clamp-3 break-words text-ink-soft">{card.notes}</p>}
    </div>
  );
}

/** Masked in lists; during one's own call the whole number can be shown, which is written to the audit log. */
function NumberLine({ call, mayReveal }: { call: CallDetail; mayReveal: boolean }) {
  const reveal = useMutation({ mutationFn: () => api<{ number: string }>(`/phone/calls/${call.id}/reveal`, { method: 'POST' }) });
  return (
    <p className="flex flex-wrap items-center gap-x-3 text-sm tabular-nums text-ink-soft">
      <span>{reveal.data?.number ?? call.number}</span>
      {call.number_masked && mayReveal && !reveal.data && (
        <button
          type="button"
          className="min-h-9 font-semibold text-primary-strong underline"
          disabled={reveal.isPending}
          onClick={() => reveal.mutate()}
        >
          Show number
        </button>
      )}
      {reveal.isError && <span className="text-danger">{problemText(reveal.error)}</span>}
    </p>
  );
}

function Transfer({ call, onDone }: { call: CallDetail; onDone: () => void }) {
  const teams = useTeams();
  const act = usePhoneAction();
  const [target, setTarget] = useState('');
  const send = (kind: 'warm' | 'cold') => {
    const [what, id] = target.split(':');
    act.mutate({ path: `/calls/${call.id}/transfer`, body: { kind, [what]: id } }, { onSuccess: onDone });
  };
  return (
    <div role="group" aria-label="Transfer the call" className="flex flex-col gap-3 rounded-xl border border-ink/10 p-3">
      {act.isError && <ErrorNote>{problemText(act.error)}</ErrorNote>}
      <SelectField label="Transfer to" value={target} onChange={(e) => setTarget(e.target.value)}>
        <option value="">Choose…</option>
        <optgroup label="Teams">
          {teams.data?.results.map((t) => (
            <option key={t.id} value={`team:${t.id}`}>
              {t.name}
            </option>
          ))}
        </optgroup>
        <optgroup label="People">
          {teams.data?.people
            .filter((p) => p.id !== call.agent?.id)
            .map((p) => (
              <option key={p.id} value={`agent:${p.id}`}>
                {p.name}
              </option>
            ))}
        </optgroup>
      </SelectField>
      <div className="flex flex-wrap gap-2">
        <Button disabled={!target || act.isPending} onClick={() => send('warm')}>
          Ask first (warm)
        </Button>
        <Button variant="secondary" disabled={!target || act.isPending} onClick={() => send('cold')}>
          Send now (cold)
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <p className="text-xs text-muted">Warm: you talk to your colleague while the caller waits. Cold: the call leaves you at once.</p>
    </div>
  );
}

/** The call I have now, with everything one can do with it. */
export function CallPanel({ phone, since }: { phone: Phone; since: number }) {
  const act = usePhoneAction();
  const [transferring, setTransferring] = useState(false);
  const call = phone.call!;
  const talk = useCounting(call.talk_seconds ?? 0, since);
  const does = (action: string, body?: object) => act.mutate({ path: `/calls/${call.id}/${action}`, body });
  const name = call.name || 'New caller';
  const asked = phone.consulted && !call.consult?.joined;
  const ringing = call.status === 'ringing' || asked;
  const mine = !phone.consulted;
  const path = call.ivr_path.map((s) => s.label).join(' › ');
  return (
    <div className="flex flex-col gap-3">
      <div>
        <p className="flex flex-wrap items-center gap-2">
          <span className="font-display text-lg font-semibold text-ink">{name}</span>
          {ringing && <Badge tone="warning">{asked ? 'A colleague asks you' : 'Incoming call'}</Badge>}
          {call.status === 'dialing' && <Badge tone="info">Dialling…</Badge>}
          {call.status === 'active' && !asked && (
            <Badge tone={call.on_hold ? 'warning' : 'success'}>{call.on_hold ? 'On hold' : 'Talking'}</Badge>
          )}
          {call.status === 'active' && !asked && (
            <span className="text-sm tabular-nums text-ink-soft" data-testid="talk-time">
              {clock(talk)}
            </span>
          )}
        </p>
        <NumberLine key={call.id} call={call} mayReveal={mine && (call.status === 'active' || call.status === 'dialing')} />
        {(call.team || path) && (
          <p className="text-sm text-muted">{[call.team?.name, path && `chose ${path}`].filter(Boolean).join(', ')}</p>
        )}
      </div>
      <CallerCard call={call} />
      {act.isError && <ErrorNote>{problemText(act.error)}</ErrorNote>}
      {ringing ? (
        <div className="flex gap-2">
          <Button className="flex-1" disabled={act.isPending} onClick={() => does('accept')}>
            <Icon name="phone" className="h-4 w-4" /> Accept
          </Button>
          <Button className="flex-1" variant="danger" disabled={act.isPending} onClick={() => does('decline')}>
            Decline
          </Button>
        </div>
      ) : (
        <>
          {mine && call.consult && (
            <div className="rounded-xl bg-primary-soft px-3 py-2 text-sm text-ink">
              <p>
                {call.consult.joined ? `You are talking to ${call.consult.name}.` : `Asking ${call.consult.name}…`} The caller waits on
                hold.
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button disabled={!call.consult.joined || act.isPending} onClick={() => does('finish-transfer')}>
                  Hand over
                </Button>
                <Button variant="secondary" disabled={act.isPending} onClick={() => does('cancel-transfer')}>
                  Back to the caller
                </Button>
              </div>
            </div>
          )}
          {!mine && (
            <p className="text-sm text-ink-soft">
              You are talking to {call.agent?.name ?? 'your colleague'}. The caller waits until the call is handed to you.
            </p>
          )}
          {mine && call.status === 'active' && transferring && <Transfer call={call} onDone={() => setTransferring(false)} />}
          {mine && call.status === 'active' && <CallAssistBox call={call.id} />}
          <div className="grid grid-cols-2 gap-2">
            {mine && call.status === 'active' && (
              <>
                <Button
                  variant="secondary"
                  aria-pressed={call.muted}
                  disabled={act.isPending}
                  onClick={() => does('mute', { on: !call.muted })}
                >
                  {call.muted ? 'Unmute' : 'Mute'}
                </Button>
                <Button
                  variant="secondary"
                  aria-pressed={call.on_hold}
                  disabled={act.isPending || Boolean(call.consult)}
                  onClick={() => does('hold', { on: !call.on_hold })}
                >
                  {call.on_hold ? 'Resume' : 'Hold'}
                </Button>
                <Button
                  variant="secondary"
                  aria-expanded={transferring}
                  disabled={Boolean(call.consult)}
                  onClick={() => setTransferring((v) => !v)}
                >
                  Transfer
                </Button>
              </>
            )}
            <Button variant="danger" disabled={act.isPending} onClick={() => does('end')}>
              {mine ? 'End call' : 'Leave'}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
