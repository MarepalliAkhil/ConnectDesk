import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { treeNodes } from './components/calls/IvrEditor';
import { clock, keyPaths, type Phone, type Tree } from './lib/calls';
import type { Dialer } from './lib/sales';
import { expectAccessible, openApp, user, type Answer } from './test/app';
import { call, callDetail, dialer, followUp, lead, leadDetail, phone, salesHome, tree, wallboard } from './test/calls';
import { contact, list } from './test/desk';

const width = (px: number) => Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: px });
beforeEach(() => width(1280));
afterEach(() => vi.useRealTimers());

/** Lets a test send what the server would send over the WebSocket. */
function liveEvents() {
  const open: { onmessage?: (e: { data: string }) => void }[] = [];
  vi.stubGlobal(
    'WebSocket',
    class {
      onmessage?: (e: { data: string }) => void;
      constructor() {
        open.push(this);
      }
      close() {}
    },
  );
  return async (event: object) => {
    await waitFor(() => expect(open.length).toBeGreaterThan(0));
    act(() => open.at(-1)!.onmessage!({ data: JSON.stringify(event) }));
  };
}

/** A phone whose state a test changes: every action is answered with what comes next. */
function fakePhone(start: Phone) {
  let now = start;
  return {
    set: (next: Phone) => (now = next),
    does: (next: Phone) => () => {
      now = next;
      return { body: now };
    },
    get: () => ({ body: now }),
  };
}

const talking = (changes = {}) => phone({ state: 'on_call', call: callDetail({ status: 'active', talk_seconds: 65, ...changes }) });
const ended = callDetail({ status: 'ended', result: 'answered', result_label: 'Answered', talk_seconds: 65 });
const sent = (calls: { key: string; body: unknown }[], key: string) => calls.filter((c) => c.key === key).at(-1)?.body;
const panel = () => screen.findByRole('region', { name: 'Phone' });

describe('softphone', () => {
  it('rings over the live connection, is accepted, held, ended and wrapped up with a ticket', async () => {
    const send = liveEvents();
    const line = fakePhone(phone());
    const { calls } = openApp('/tickets', user('agent'), {
      'GET /phone/me': line.get,
      'POST /phone/calls/p1/accept': line.does(talking()),
      'POST /phone/calls/p1/hold': line.does(talking({ on_hold: true })),
      'POST /phone/calls/p1/end': line.does(phone({ state: 'wrap_up', wrap_up_left: 30, to_wrap_up: ended })),
      'POST /phone/calls/p1/wrap-up': () => {
        line.set(phone());
        return { body: { ticket: { id: 'k9', number: 'CD-000009' } } };
      },
    });
    expect(await screen.findByRole('button', { name: 'Phone' })).toBeInTheDocument();
    line.set(phone({ call: callDetail() }));
    await send({ kind: 'call_ringing', call: 'p1' });
    const box = await panel();
    expect(within(box).getByText('Incoming call')).toBeInTheDocument();
    expect(within(box).getByText('Simulated')).toBeInTheDocument();
    expect(within(box).getByText('Prefers a call')).toBeInTheDocument();
    expect(screen.getByText('Incoming call from Mina Das')).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(within(box).getByRole('button', { name: 'Accept' }));
    expect(await within(box).findByTestId('talk-time')).toHaveTextContent(/1:0\d/);
    await userEvent.click(within(box).getByRole('button', { name: 'Hold' }));
    expect(sent(calls, 'POST /phone/calls/p1/hold')).toEqual({ on: true });
    expect(await within(box).findByRole('button', { name: 'Resume' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(within(box).getByRole('button', { name: 'End call' }));
    const save = await within(box).findByRole('button', { name: 'Save and finish' });
    expect(save).toBeDisabled();
    await userEvent.selectOptions(within(box).getByLabelText(/Disposition/), 'resolved');
    await userEvent.type(within(box).getByLabelText('Call notes'), 'All good');
    await userEvent.click(within(box).getByLabelText('Create ticket from call'));
    await expectAccessible();
    await userEvent.click(save);
    expect(sent(calls, 'POST /phone/calls/p1/wrap-up')).toEqual({ disposition: 'resolved', notes: 'All good', create_ticket: true });
    expect(await within(box).findByRole('link', { name: 'Open CD-000009' })).toHaveAttribute('href', '/tickets/k9');
  });

  it('declines a stranger, and says that nobody has the number', async () => {
    const line = fakePhone(phone({ call: callDetail({ card: null, contact: null, name: '' }) }));
    const { calls } = openApp('/tickets', user('agent'), {
      'GET /phone/me': line.get,
      'POST /phone/calls/p1/decline': line.does(phone()),
    });
    const box = await panel();
    expect(within(box).getByText('New caller')).toBeInTheDocument();
    await userEvent.click(within(box).getByRole('button', { name: 'Decline' }));
    await waitFor(() => expect(within(box).queryByText('Incoming call')).not.toBeInTheDocument());
    expect(calls.some((c) => c.key.endsWith('/decline'))).toBe(true);
  });

  it('asks a colleague first (warm), then hands over', async () => {
    const line = fakePhone(talking());
    const asked = (joined: boolean) => talking({ on_hold: true, consult: { id: 'u9', name: 'Other Team', joined } });
    const { calls } = openApp('/tickets', user('agent'), {
      'GET /phone/me': line.get,
      'POST /phone/calls/p1/transfer': line.does(asked(false)),
      'POST /phone/calls/p1/finish-transfer': line.does(phone({ state: 'wrap_up', wrap_up_left: 9 })),
    });
    const send = async (kind: RegExp) => {
      await userEvent.click(within(await panel()).getByRole('button', { name: 'Transfer' }));
      await screen.findByRole('option', { name: 'Other Team' });
      await userEvent.selectOptions(screen.getByLabelText('Transfer to'), 'agent:u9');
      await userEvent.click(screen.getByRole('button', { name: kind }));
    };
    await send(/warm/);
    expect(sent(calls, 'POST /phone/calls/p1/transfer')).toEqual({ kind: 'warm', agent: 'u9' });
    expect(await screen.findByText(/Asking Other Team/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hand over' })).toBeDisabled();
    line.set(asked(true));
    expect(await screen.findByText(/You are talking to Other Team/, {}, { timeout: 7000 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Hand over' }));
    expect(await screen.findByText(/Wrap-up: 0:0\d/)).toBeInTheDocument();
  }, 15_000);

  it('shows the words of a refusal, such as nobody being available for a cold transfer', async () => {
    openApp('/tickets', user('agent'), {
      'GET /phone/me': talking(),
      'POST /phone/calls/p1/transfer': () => ({ status: 400, body: { detail: 'Other Team is not available now.' } }),
    });
    await userEvent.click(within(await panel()).getByRole('button', { name: 'Transfer' }));
    const target = screen.getByLabelText('Transfer to');
    await within(target).findByRole('option', { name: 'Support' });
    await userEvent.selectOptions(target, 'team:t1');
    await userEvent.click(screen.getByRole('button', { name: /cold/ }));
    expect(await screen.findByText('Other Team is not available now.')).toBeInTheDocument();
  });

  it('dials with the keypad and by a click on a contact', async () => {
    const line = fakePhone(phone());
    const { calls } = openApp('/contacts/c1', user('agent'), {
      'GET /phone/me': line.get,
      'POST /phone/dial': line.does(phone({ state: 'on_call', call: callDetail({ status: 'dialing', direction: 'outgoing' }) })),
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Phone' }));
    for (const key of ['9', '0', '#']) await userEvent.click(screen.getByRole('button', { name: key }));
    expect(screen.getByLabelText('Number to call')).toHaveValue('90#');
    await userEvent.click(screen.getByRole('button', { name: 'Call Mina Das' }));
    expect(sent(calls, 'POST /phone/dial')).toEqual({ contact: 'c1' });
    expect(await screen.findByText('Dialling…')).toBeInTheDocument();
  });

  it('shows a masked number only after asking for it', async () => {
    openApp('/tickets', user('sales_rep'), {
      'GET /phone/me': talking({ number: '•••••• 1000', number_masked: true }),
      'POST /phone/calls/p1/reveal': { number: '+91 90000 11000' },
    });
    const box = await panel();
    expect(within(box).getByText('•••••• 1000')).toBeInTheDocument();
    await userEvent.click(within(box).getByRole('button', { name: 'Show number' }));
    expect(await within(box).findByText('+91 90000 11000')).toBeInTheDocument();
  });

  it('switches the state in the header, and offers only what may be chosen', async () => {
    const line = fakePhone(phone());
    const { calls } = openApp('/tickets', user('agent'), {
      'GET /phone/me': line.get,
      'PUT /phone/state': line.does(phone({ state: 'break' })),
    });
    const state = await screen.findByLabelText('My state');
    expect(
      within(state)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Available', 'On a break', 'Offline']);
    await userEvent.selectOptions(state, 'break');
    expect(sent(calls, 'PUT /phone/state')).toEqual({ state: 'break' });
    await waitFor(() => expect(state).toHaveValue('break'));
  });

  it('is not there for a viewer', async () => {
    const { calls } = openApp('/calls', user('viewer'));
    await screen.findByRole('heading', { level: 1, name: 'Calls' });
    expect(screen.queryByRole('button', { name: 'Phone' })).not.toBeInTheDocument();
    expect(calls.some((c) => c.key === 'GET /phone/me')).toBe(false);
  });

  it('works on a phone 390 px wide', async () => {
    width(390);
    openApp('/dashboard', user('agent'), { 'GET /phone/me': phone({ call: callDetail() }) });
    expect(within(await panel()).getByRole('button', { name: 'Accept' })).toBeInTheDocument();
    expect(await screen.findByLabelText('My state')).toBeInTheDocument();
    await expectAccessible();
  });
});

describe('contacts with a masked number', () => {
  it('never sends the dots back', async () => {
    const masked = { ...contact, phone: '•••••• 1000', phone_masked: true, timeline: [], duplicates: [] };
    const { calls } = openApp('/contacts/c1', user('sales_rep'), { 'GET /contacts/c1': masked, 'PATCH /contacts/c1': masked });
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    expect(screen.getByLabelText('Phone', { selector: 'input' })).toHaveValue('');
    await userEvent.click(screen.getByRole('button', { name: 'Save contact' }));
    await waitFor(() => expect(sent(calls, 'PATCH /contacts/c1')).toBeDefined());
    expect(sent(calls, 'PATCH /contacts/c1')).not.toHaveProperty('phone');
  });
});

describe('wallboard and simulator', () => {
  it('follows live events', async () => {
    const send = liveEvents();
    let waiting = 1;
    openApp('/wallboard', user('supervisor'), { 'GET /phone/wallboard': () => ({ body: { ...wallboard, waiting } }) });
    const now = await screen.findByLabelText('Now and today');
    expect(within(now).getByText('Calls waiting').nextSibling).toHaveTextContent('1');
    waiting = 7;
    await send({ kind: 'calls_changed' });
    await waitFor(() => expect(within(now).getByText('Calls waiting').nextSibling).toHaveTextContent('7'), { timeout: 3000 });
    expect(screen.getByRole('row', { name: /Asha Rao Available 1:0\d Support/ })).toBeInTheDocument();
  });

  it('starts a call with keys, and plays the caller', async () => {
    const inMenu = { ...call, status: 'ivr' as const, ivr_path: [{ digit: '2', label: 'Help' }], team: null, agent: null };
    const { calls } = openApp('/wallboard', user('supervisor'), {
      'GET /phone/simulate': { calls: [inMenu], menu: tree, open: false },
      'POST /phone/simulate': call,
      'POST /phone/simulate/p1': call,
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Mina Das presses 1: Lamps' }));
    expect(sent(calls, 'POST /phone/simulate/p1')).toEqual({ act: 'key', key: '1' });
    await userEvent.click(screen.getByRole('button', { name: 'Simulate incoming call' }));
    await screen.findByRole('option', { name: 'Mina Das' });
    await userEvent.selectOptions(screen.getByLabelText('Keys pressed in the menu'), '21');
    // The desk is closed, so the box that treats it as open is ticked beforehand.
    expect(screen.getByLabelText('Treat the desk as open')).toBeChecked();
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Start the call' }));
    await waitFor(() =>
      expect(sent(calls, 'POST /phone/simulate')).toEqual({ contact: 'c1', keys: '21', ignore_hours: true, takes_callback: false }),
    );
  });

  it('knows every way through the menu', () => {
    expect(keyPaths(tree)).toEqual([
      { keys: '1', label: 'Sales' },
      { keys: '21', label: 'Help › Lamps' },
    ]);
    expect([0, 75, 3700].map(clock)).toEqual(['0:00', '1:15', '1:01:40']);
  });
});

describe('calls page', () => {
  it('shows a call, with the transcript marked as a sample', async () => {
    const text = [{ who: 'agent', text: 'Hello, how can I help?', at: 2 }];
    openApp('/calls', user('agent'), { 'GET /phone/calls/p1': { ...ended, sample_transcript: text } });
    await userEvent.click(await screen.findByRole('button', { name: /Mina Das/ }));
    expect(await screen.findByText('Sample transcript')).toBeInTheDocument();
    expect(screen.getByText(/Invented for the demo/)).toBeInTheDocument();
    await expectAccessible();
  });

  it('lists callbacks with their timer, takes one and calls back', async () => {
    const { calls } = openApp('/calls?tab=callbacks', user('agent'), {
      'PATCH /phone/callbacks/b1': {},
      'POST /phone/dial': phone(),
    });
    expect(await screen.findByText('Late by 2 min 00 s')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Take Mina Das' }));
    expect(sent(calls, 'PATCH /phone/callbacks/b1')).toEqual({ mine: true });
    await userEvent.click(screen.getByRole('button', { name: 'Call back Mina Das' }));
    expect(sent(calls, 'POST /phone/dial')).toEqual({ callback: 'b1' });
    await expectAccessible();
  });
});

describe('phone menu editor', () => {
  const answers = (problems: object[] = []): Record<string, Answer> => ({
    'PUT /phone/ivr': (body: unknown) => ({ body: { tree: (body as { tree: Tree }).tree, problems } }),
  });

  it('moves with the arrow keys, edits with Enter, and removes with Delete', async () => {
    const { calls } = openApp('/settings/calls', user('admin'), answers());
    const menu = await screen.findByRole('tree', { name: 'Phone menu' });
    const items = within(menu).getAllByRole('treeitem');
    expect(items.map((i) => i.getAttribute('aria-level'))).toEqual(['1', '2', '2', '3', '4']);
    items[0].focus();
    await userEvent.keyboard('{ArrowDown}');
    await waitFor(() => expect(items[1]).toHaveFocus());
    await userEvent.keyboard('{Enter}');
    expect(screen.getByLabelText('Key')).toHaveFocus();
    await userEvent.clear(screen.getByLabelText('Name of the option'));
    await userEvent.type(screen.getByLabelText('Name of the option'), 'New orders');
    expect(items[1]).toHaveTextContent('New orders');
    items[2].focus();
    await userEvent.click(items[2]);
    await userEvent.keyboard('{Delete}');
    expect(within(menu).getAllByRole('treeitem')).toHaveLength(2); // the menu below it went too
    expect(screen.getByText(/Key 2, Help, was removed/)).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(within(menu).getAllByRole('treeitem')).toHaveLength(5);
    await userEvent.click(screen.getByRole('button', { name: 'Save phone menu' }));
    const body = sent(calls, 'PUT /phone/ivr') as { tree: Tree };
    expect(body.tree.menus.main.options[0].label).toBe('New orders');
  });

  it('makes a new menu for a new branch, and does not save while something is missing', async () => {
    openApp('/settings/calls', user('admin'), answers([{ menu: 'main', digit: '1', message: 'Key 1 needs a team.' }]));
    const menu = await screen.findByRole('tree', { name: 'Phone menu' });
    await userEvent.click(within(menu).getAllByRole('treeitem')[1]);
    await userEvent.selectOptions(screen.getByLabelText('What happens'), 'menu');
    expect(within(menu).getAllByRole('treeitem')).toHaveLength(6);
    expect(await screen.findByText('Key 1 needs a team.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save phone menu' })).toBeDisabled();
  });

  it('only shows a supervisor how it is, and survives a loop', async () => {
    openApp('/settings/calls', user('supervisor'));
    expect(await screen.findByLabelText('What the caller hears')).toBeDisabled();
    await screen.findByLabelText('Wrap-up (seconds)');
    expect(screen.queryByRole('button', { name: /^Save|Add an option|Remove/ })).not.toBeInTheDocument();
    const loop: Tree = { start: 'a', menus: { a: { prompt: '', options: [{ digit: '1', label: 'x', action: 'menu', menu: 'a' }] } } };
    expect(treeNodes(loop)).toHaveLength(2);
    expect(keyPaths(loop)).toEqual([]);
  });
});

describe('power dialer', () => {
  const session = (state: 'running' | 'paused', skipped = [{ lead: 'l2', name: 'Bala', reason: 'On the do-not-call list' }]) => ({
    ...{ state, campaign: { id: 'g1', name: 'Spring' }, skipped, waiting: 5, total: 10, done: 4 },
  });
  const onLine = { ...call, name: 'Tara Jain', attempt: 'a1', status: 'active' as const, direction: 'outgoing' as const };
  const attempt = (over: boolean): Dialer['attempt'] => ({
    ...{ id: 'a1', lead, script: 'Hello Tara, two minutes?', campaign: 'Spring', call: onLine, ended: over, answered: true },
  });

  it('calls, asks for the outcome, then goes on to the next lead by itself until paused', async () => {
    let d = dialer();
    const line = fakePhone(phone());
    const answer = () => ({ body: d });
    const { calls } = openApp('/calling', user('sales_rep'), {
      'GET /dialer': answer,
      'GET /phone/me': line.get,
      'POST /dialer': () => {
        d = dialer({ session: session('running') });
        return answer();
      },
      'POST /dialer/next': () => {
        d = dialer({ session: session('running'), attempt: attempt(false) });
        line.set(phone({ state: 'on_call', call: callDetail({ ...onLine, card: null, talk_seconds: 3 }) }));
        return answer();
      },
      'POST /phone/calls/p1/end': () => {
        d = dialer({ session: session('running'), attempt: attempt(true) });
        return line.does(phone({ state: 'wrap_up', wrap_up_left: 1, to_wrap_up: { ...ended, attempt: 'a1' } }))();
      },
      'POST /sales/attempts/a1/outcome': () => {
        d = dialer({ session: session('running') });
        line.set(phone());
        return { body: {} };
      },
      'PATCH /dialer': () => {
        d = dialer({ session: session('paused') });
        return answer();
      },
    });
    const nexts = () => calls.filter((c) => c.key === 'POST /dialer/next').length;
    await userEvent.click(await screen.findByRole('button', { name: 'Start calling' }));
    expect(sent(calls, 'POST /dialer')).toEqual({ campaign: 'g1' });
    expect(await screen.findByText('Hello Tara, two minutes?')).toBeInTheDocument();
    expect(nexts()).toBe(1);
    // The call is in the page, not twice.
    expect(screen.queryByRole('region', { name: 'Phone' })).not.toBeInTheDocument();
    expect(within(screen.getByRole('list', { name: 'Skipped leads' })).getByText('On the do-not-call list')).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(await screen.findByRole('button', { name: 'End call' }));
    await userEvent.click(await screen.findByRole('radio', { name: 'Callback requested' }));
    expect(screen.getByLabelText('Call again at')).not.toHaveValue('');
    await expectAccessible();
    await userEvent.click(screen.getByRole('radio', { name: 'Interested' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save outcome' }));
    expect(sent(calls, 'POST /sales/attempts/a1/outcome')).toEqual({ outcome: 'interested', notes: '' });
    await waitFor(() => expect(nexts()).toBe(2));
    await userEvent.click(await screen.findByRole('button', { name: 'Pause' }));
    expect(sent(calls, 'PATCH /dialer')).toEqual({ state: 'paused' });
    expect(await screen.findByRole('button', { name: 'Resume' })).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 900));
    expect(nexts()).toBe(2);
  }, 20_000);

  it('waits for the wrap-up, unless asked to go on now', async () => {
    const { calls } = openApp('/calling', user('sales_rep'), {
      'GET /dialer': dialer({ session: session('running') }),
      'GET /phone/me': phone({ state: 'wrap_up', wrap_up_left: 25 }),
      'POST /dialer/next': dialer({ session: session('running') }),
    });
    const now = await screen.findByRole('button', { name: 'Next lead now' });
    await new Promise((resolve) => setTimeout(resolve, 900));
    expect(calls.some((c) => c.key === 'POST /dialer/next')).toBe(false);
    await userEvent.click(now);
    expect(sent(calls, 'POST /dialer/next')).toEqual({ now: true });
  });

  it('lists today’s calls with the overdue ones marked', async () => {
    openApp('/calling', user('sales_rep'));
    expect(await screen.findByText('Overdue')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Call Tara Jain' })).toBeInTheDocument();
  });
});

describe('leads and campaigns', () => {
  it('imports a CSV after showing what would happen', async () => {
    const report = {
      ...{ columns: ['Who', 'Mobile'], mapping: { phone: 1 }, sample: [['Asha', '80000 20001']], total: 3, ready: 0, imported: 0 },
      ...{ duplicates: [], errors: [] },
    };
    const { calls } = openApp('/leads', user('supervisor'), {
      'POST /leads/import': (body: unknown) => {
        const b = body as { mapping?: object; commit?: boolean };
        if (b.commit) return { status: 201, body: { ...report, mapping: b.mapping, ready: 1, imported: 1 } };
        if (!b.mapping) return { body: report };
        return {
          body: {
            ...{ ...report, mapping: b.mapping, ready: 1, errors: [{ row: 4, name: '', message: 'The name is empty.' }] },
            duplicates: [{ row: 3, name: 'Bala', message: 'Already a lead.' }],
          },
        };
      },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Import CSV' }));
    await userEvent.upload(
      screen.getByLabelText('CSV file'),
      new File(['Who,Mobile\nAsha,80000 20001'], 'leads.csv', { type: 'text/csv' }),
    );
    await userEvent.selectOptions(await screen.findByLabelText('Name'), '0');
    expect(await screen.findByText(/Row 3, Bala: Already a lead\./)).toBeInTheDocument();
    expect(screen.getByText(/Row 4: The name is empty\./)).toBeInTheDocument();
    await expectAccessible();
    await userEvent.type(screen.getByLabelText('Consent source', { selector: 'input' }), 'Fair');
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 lead' }));
    expect(await screen.findByText(/1 lead imported/)).toBeInTheDocument();
    expect(sent(calls, 'POST /leads/import')).toMatchObject({ mapping: { phone: 1, name: 0 }, commit: true, consent_source: 'Fair' });
  });

  it('explains why a lead cannot be called, and does not send a masked number back', async () => {
    const { calls } = openApp('/leads/l1', user('sales_rep'), {
      'GET /leads/l1': { ...leadDetail, not_callable: 'On the do-not-call list' },
      'PATCH /leads/l1': lead,
    });
    expect(await screen.findByText(/cannot be called now. On the do-not-call list/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Call' })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Edit' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save lead' }));
    await waitFor(() => expect(sent(calls, 'PATCH /leads/l1')).toBeDefined());
    expect(sent(calls, 'PATCH /leads/l1')).not.toHaveProperty('phone');
    expect(sent(calls, 'PATCH /leads/l1')).not.toHaveProperty('owner');
  });

  it('blocks a number by its lead', async () => {
    const { calls } = openApp('/leads/l1', user('sales_rep'), { 'POST /dnc': () => ({ status: 201, body: {} }) });
    await userEvent.click(await screen.findByRole('button', { name: 'Never call this number' }));
    await waitFor(() => expect(sent(calls, 'POST /dnc')).toEqual({ lead: 'l1', reason: 'Asked not to be called' }));
  });

  it('gives a viewer nothing to change', async () => {
    for (const path of ['/leads', '/leads/l1', '/campaigns', '/campaigns/g1']) {
      const page = openApp(path, user('viewer'));
      await screen.findByRole('heading', { level: 1 });
      await waitFor(() => expect(screen.queryByText(/^Loading/)).not.toBeInTheDocument());
      expect(screen.queryByRole('button', { name: /^(New|Import|Edit|Add|Call|Plan|Go to|Move|Done|Mark|Never)/ })).not.toBeInTheDocument();
      page.unmount();
    }
  });

  it('gives a rep no choice of person in the performance numbers', async () => {
    openApp('/performance', user('sales_rep'));
    expect(await screen.findByRole('row', { name: /Asha Rao 10 60%/ })).toBeInTheDocument();
    expect(screen.queryByLabelText('Rep')).not.toBeInTheDocument();
  });
});

describe('home', () => {
  it('starts a sales rep with their follow-ups and campaigns', async () => {
    openApp('/dashboard', user('sales_rep'), { 'GET /sales/home': salesHome, 'GET /follow-ups': list(followUp) });
    expect(await screen.findByText('1 overdue', { exact: false, selector: 'strong' })).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Progress of Spring' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Start calling' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Sales calling' })).toBeInTheDocument();
  });

  it('shows a supervisor the call centre and the leaderboard', async () => {
    openApp('/dashboard', user('supervisor'));
    expect(await screen.findByRole('list', { name: 'Call centre now' })).toHaveTextContent('Calls waiting');
    expect(await screen.findByRole('row', { name: /Asha Rao 10 60%/ })).toBeInTheDocument();
  });

  it('shows an agent their state, calls and callbacks', async () => {
    openApp('/dashboard', user('agent'), {
      'GET /phone/home': { me: { state: 'break', handled: 4 }, callbacks: { open: 3, late: 1 }, wallboard: null },
      'GET /sales/home': { rep: null, leaderboard: null },
    });
    const tiles = await screen.findByRole('list', { name: 'My calls' });
    expect(tiles).toHaveTextContent('My stateOn a breakCalls handled today4Callbacks due, 1 late3');
  });
});
