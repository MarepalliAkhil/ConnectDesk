import { useDeferredValue, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Badge, Button, Card, CheckboxField, ErrorNote, SelectField, TextField } from '@/components/ui';
import { Dialog } from '@/components/Dialog';
import { api, ApiError, problemText, qs } from '@/lib/api';
import { CALL_STATUS, clock, keyPaths, refreshCalls, useCounting, type Call, type Line, type Tree } from '@/lib/calls';
import type { Contact, Paginated } from '@/lib/types';

export function SimulateDialog({ line, onClose }: { line: Line; onClose: () => void }) {
  const client = useQueryClient();
  const [kind, setKind] = useState<'contact' | 'number'>('contact');
  const [q, setQ] = useState('');
  const [values, setValues] = useState({ contact: '', number: '+91 70000 12345', keys: '', patience: '', takes_callback: false });
  const [asOpen, setAsOpen] = useState(!line.open);
  const search = useDeferredValue(q.trim());
  const found = useQuery({
    queryKey: ['contacts', 'simulate', search],
    queryFn: () => api<Paginated<Contact>>(`/contacts${qs({ q: search, page_size: 25 })}`),
    placeholderData: (previous) => previous,
  });
  const people = (found.data?.results ?? []).filter((c) => c.phone);
  const contact = values.contact || people[0]?.id || '';
  const start = useMutation({
    mutationFn: () =>
      api<Call>('/phone/simulate', {
        method: 'POST',
        body: {
          ...(kind === 'contact' ? { contact } : { number: values.number }),
          keys: values.keys,
          ignore_hours: asOpen,
          takes_callback: values.takes_callback,
          ...(values.patience && { patience: Number(values.patience) }),
        },
      }),
    onSuccess: () => {
      refreshCalls(client);
      onClose();
    },
  });
  const errors = start.error instanceof ApiError ? start.error.fieldErrors : {};
  return (
    <Dialog
      title="Simulate an incoming call"
      description="It goes through the menu, the queue and the routing like any call. No phone rings."
      onClose={onClose}
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          start.mutate();
        }}
      >
        {start.isError && !Object.keys(errors).length && <ErrorNote>{problemText(start.error)}</ErrorNote>}
        <SelectField label="Who calls" value={kind} onChange={(e) => setKind(e.target.value as 'contact' | 'number')} data-autofocus>
          <option value="contact">One of our contacts</option>
          <option value="number">Another number</option>
        </SelectField>
        {kind === 'contact' ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField label="Find by name" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
            <SelectField
              label="Contact"
              value={contact}
              error={errors.contact ?? errors.number}
              onChange={(e) => setValues({ ...values, contact: e.target.value })}
            >
              {people.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
              {!people.length && <option value="">Nobody found</option>}
            </SelectField>
          </div>
        ) : (
          <TextField
            label="Number"
            type="tel"
            value={values.number}
            error={errors.number}
            onChange={(e) => setValues({ ...values, number: e.target.value })}
          />
        )}
        <SelectField
          label="Keys pressed in the menu"
          value={values.keys}
          error={errors.keys}
          onChange={(e) => setValues({ ...values, keys: e.target.value })}
        >
          <option value="">None yet: I press them myself</option>
          {keyPaths(line.menu).map((p) => (
            <option key={p.keys} value={p.keys}>
              {p.keys.split('').join(', then ')}: {p.label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Hangs up when nobody answers"
          value={values.patience}
          onChange={(e) => setValues({ ...values, patience: e.target.value })}
        >
          <option value="">Never</option>
          <option value="15">After 15 seconds</option>
          <option value="45">After 45 seconds</option>
          <option value="120">After 2 minutes</option>
        </SelectField>
        <CheckboxField
          label="Asks for a callback when the wait is long"
          checked={values.takes_callback}
          onChange={(e) => setValues({ ...values, takes_callback: e.target.checked })}
        />
        <CheckboxField
          label="Treat the desk as open"
          hint={line.open ? 'The desk is open now anyway.' : 'The desk is closed now. Without this, the call goes to the after-hours rule.'}
          checked={asOpen}
          onChange={(e) => setAsOpen(e.target.checked)}
        />
        <Button type="submit" disabled={start.isPending || (kind === 'contact' && !contact)}>
          {start.isPending ? 'Calling…' : 'Start the call'}
        </Button>
      </form>
    </Dialog>
  );
}

function CallerRow({ call, menu, since }: { call: Call; menu: Tree; since: number }) {
  const client = useQueryClient();
  const waited = useCounting(call.wait_seconds ?? 0, since);
  const act = useMutation({
    mutationFn: (body: object) => api(`/phone/simulate/${call.id}`, { method: 'POST', body }),
    onSettled: () => refreshCalls(client),
  });
  const name = call.name || call.number;
  // Where the caller is in the menu: follow the keys pressed so far.
  let here = menu.start;
  for (const step of call.ivr_path) here = menu.menus[here]?.options.find((o) => o.digit === step.digit)?.menu ?? here;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <span className="min-w-0 flex-1 text-sm">
        <span className="font-semibold text-ink">{name}</span>{' '}
        <Badge tone={call.status === 'active' ? 'success' : 'info'}>{CALL_STATUS[call.status]}</Badge>
        <span className="block text-ink-soft">
          {[call.team?.name, call.agent && `with ${call.agent.name}`, call.status === 'queued' && `waits ${clock(waited)}`]
            .filter(Boolean)
            .join(', ')}
        </span>
        {act.isError && <span className="block text-danger">{problemText(act.error)}</span>}
      </span>
      <span className="flex flex-wrap gap-2">
        {call.status === 'ivr' &&
          menu.menus[here]?.options.map((o) => (
            <Button
              key={o.digit}
              variant="secondary"
              disabled={act.isPending}
              aria-label={`${name} presses ${o.digit}: ${o.label}`}
              onClick={() => act.mutate({ act: 'key', key: o.digit })}
            >
              {o.digit} {o.label}
            </Button>
          ))}
        {call.status === 'queued' && (
          <Button
            variant="secondary"
            disabled={act.isPending}
            aria-label={`${name} asks for a callback`}
            onClick={() => act.mutate({ act: 'key', key: '*' })}
          >
            Ask for a callback
          </Button>
        )}
        <Button variant="ghost" disabled={act.isPending} aria-label={`${name} hangs up`} onClick={() => act.mutate({ act: 'hang_up' })}>
          Hang up
        </Button>
      </span>
    </li>
  );
}

/** The callers on the line, played by the supervisor. */
export function SimulatedCallers({ line, since }: { line: Line; since: number }) {
  if (!line.calls.length) return null;
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Simulated callers</h2>
      <p className="text-sm text-muted">Play the caller: press keys, ask for a callback or hang up.</p>
      <ul className="mt-2 divide-y divide-ink/10">
        {line.calls.map((c) => (
          <CallerRow key={c.id} call={c} menu={line.menu} since={since} />
        ))}
      </ul>
    </Card>
  );
}
