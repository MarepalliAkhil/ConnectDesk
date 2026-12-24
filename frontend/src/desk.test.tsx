import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { advance, duration } from './lib/sla';
import { expectAccessible, openApp, user } from './test/app';
import { conversation, conversationDetail, list, sla, ticketDetail } from './test/desk';

const width = (px: number) => Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: px });
beforeEach(() => width(1280));
afterEach(() => vi.useRealTimers());

const lastQuery = (calls: { key: string; url: string }[], key: string) =>
  Object.fromEntries(new URL(calls.filter((c) => c.key === key).at(-1)!.url, 'http://x').searchParams);

describe('inbox', () => {
  it('filters by view, channel, assignee, team, priority, tag and unread, and clears them again', async () => {
    const { calls } = openApp('/inbox', user('agent'));
    await userEvent.click(await screen.findByRole('button', { name: /Breaching soon/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Filters' }));
    await screen.findByRole('option', { name: 'Asha Rao' });
    await userEvent.selectOptions(screen.getByLabelText('Channel'), 'chat');
    await userEvent.selectOptions(screen.getByLabelText('Assignee'), 'none');
    await userEvent.selectOptions(screen.getByLabelText('Team'), 't1');
    await userEvent.selectOptions(screen.getByLabelText('Priority'), 'urgent');
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'open');
    await userEvent.click(screen.getByLabelText('Unread only'));
    await userEvent.type(screen.getByLabelText('Tag'), 'vip');
    const all = {
      view: 'breaching',
      channel: 'chat',
      assignee: 'none',
      team: 't1',
      priority: 'urgent',
      status: 'open',
      unread: '1',
      tag: 'vip',
    };
    await waitFor(() => expect(lastQuery(calls, 'GET /inbox')).toEqual(all));
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => expect(lastQuery(calls, 'GET /inbox')).toEqual({ view: 'breaching' }));
    expect(screen.getByLabelText('Tag')).toHaveValue('');
    // The cleared tag does not come back a moment later.
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(lastQuery(calls, 'GET /inbox')).toEqual({ view: 'breaching' });
  });

  it('searches once the typing stops, and starts from filters in the address', async () => {
    const { calls } = openApp('/inbox?channel=email', user('agent'));
    await userEvent.type(await screen.findByLabelText('Search conversations'), 'lamp');
    await waitFor(() => expect(lastQuery(calls, 'GET /inbox')).toEqual({ channel: 'email', q: 'lamp' }));
    expect(calls.filter((c) => c.key === 'GET /inbox')).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Filters (1)' })).toBeInTheDocument();
  });

  it('opens a conversation, marks it read and tells notes from messages', async () => {
    const { calls } = openApp('/inbox/v1', user('agent'), {
      'GET /inbox/v1': { ...conversationDetail, unread: true },
      'PATCH /inbox/v1': conversationDetail,
    });
    expect(await screen.findByRole('heading', { level: 1, name: 'Broken lamp' })).toBeInTheDocument();
    await waitFor(() => expect(calls.find((c) => c.key === 'PATCH /inbox/v1')?.body).toEqual({ unread: false }));
    const log = screen.getByRole('log', { name: 'Messages' });
    expect(within(log).getByText('Ask the workshop').closest('li')).toHaveTextContent('Internal note, only your team sees it');
    expect(within(log).getByText('It broke.').closest('li')).not.toHaveTextContent('Internal note');
  });

  it('fills in a canned response, then sends the answer', async () => {
    const { calls } = openApp('/inbox/v1', user('agent'), {
      'GET /canned/r1': { text: 'Hello Mina', empty: ['ticket.number'] },
      'POST /inbox/v1/reply': {},
    });
    await userEvent.selectOptions(await screen.findByLabelText('Insert a canned response'), 'r1');
    await waitFor(() => expect(screen.getByLabelText('Your answer')).toHaveValue('Hello Mina'));
    expect(screen.getByText(/Nothing to fill in for ticket.number/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Send answer' }));
    await waitFor(() => expect(calls.find((c) => c.key === 'POST /inbox/v1/reply')?.body).toEqual({ body: 'Hello Mina' }));
    await waitFor(() => expect(screen.getByLabelText('Your answer')).toHaveValue(''));
  });

  it('sends a note to the notes address, never as an answer', async () => {
    const { calls } = openApp('/inbox/v1', user('agent'), { 'POST /inbox/v1/notes': {} });
    await userEvent.click(await screen.findByRole('radio', { name: 'Internal note' }));
    await userEvent.type(screen.getByLabelText('Note for your team'), 'Careful');
    expect(screen.getByText('The customer never sees this.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Save note' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /inbox/v1/notes')).toBe(true));
    expect(calls.some((c) => c.key === 'POST /inbox/v1/reply')).toBe(false);
  });

  it('offers a viewer nothing to change, and changes nothing by opening', async () => {
    const { calls } = openApp('/inbox/v1', user('viewer'), { 'GET /inbox/v1': { ...conversationDetail, unread: true, ticket: null } });
    await screen.findByRole('heading', { level: 1, name: 'Broken lamp' });
    for (const name of [/Send/, /Save/, 'Create ticket']) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Assignee')).not.toBeInTheDocument();
    expect(calls.every((c) => c.key.startsWith('GET') || c.key === 'POST /realtime/ticket')).toBe(true);
  });
});

describe('ticket timers', () => {
  it('shows the time in words', () => {
    expect([0, 59, 60, 3599, 3600, 12_000, -90].map(duration)).toEqual([
      ...['0 s', '59 s', '1 min 00 s', '59 min 59 s', '1 h 0 min', '3 h 20 min', '1 min 30 s'],
    ]);
  });

  it('moves from fine to soon to breached by the rules of the server', () => {
    const target = { state: 'ok' as const, left: 300, target: 1000, due_at: null };
    expect(advance(target, 100).state).toBe('ok'); // exactly 20 percent left is not under it
    expect(advance(target, 101).state).toBe('soon');
    expect(advance(target, 300).state).toBe('soon');
    expect(advance(target, 301)).toEqual({ left: -1, state: 'breached' });
    expect(advance({ ...target, state: 'met' }, 5000).state).toBe('met');
  });

  it('counts down on the ticket page and turns to breached without a reload', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const near = sla({ first_response: { state: 'soon', left: 65, target: 1800, due_at: null } });
    openApp('/tickets/k1', user('agent'), { 'GET /tickets/k1': { ...ticketDetail, sla: near } });
    const timer = await screen.findByTestId('timer-first');
    expect(timer).toHaveTextContent(/Breaching soon, 1 min 0\d s left/);
    expect(screen.getByTestId('timer-resolution')).toHaveTextContent('22 h 13 min left');
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(timer).toHaveTextContent(/Breaching soon, 5\d s left/);
  });

  it('stands still while the ticket waits for the customer', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const paused = sla({ state: 'paused', paused: true, running: false, next: 'resolution', first_response: null });
    openApp('/tickets/k1', user('agent'), { 'GET /tickets/k1': { ...ticketDetail, status: 'pending', sla: paused } });
    const timer = await screen.findByTestId('timer-resolution');
    const before = timer.textContent;
    expect(before).toMatch(/^Paused, 22 h/);
    await act(() => vi.advanceTimersByTimeAsync(120_000));
    expect(timer).toHaveTextContent(before!);
    expect(screen.getByText(/The clock waits while the customer/)).toBeInTheDocument();
  });

  it('shows the state in the inbox too', async () => {
    const late = sla({ state: 'breached', next: 'resolution', resolution: { state: 'breached', left: -3600, target: 100, due_at: null } });
    const row = { ...conversation, ticket: { ...conversation.ticket!, sla: late } };
    openApp('/inbox', user('agent'), { 'GET /inbox': { ...list(row), views: { mine: 0, unassigned: 0, breaching: 0 } } });
    expect(await screen.findByText(/Breached, 1 h 0 min late/)).toBeInTheDocument();
  });
});

describe('ticket page', () => {
  it('changes status and assignee, offering only people who may be assigned', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'), { 'PATCH /tickets/k1': ticketDetail });
    await screen.findByRole('option', { name: 'Asha Rao' });
    expect(screen.queryByRole('option', { name: 'Other Team' })).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'pending');
    await waitFor(() => expect(calls.find((c) => c.key === 'PATCH /tickets/k1')?.body).toEqual({ status: 'pending' }));
  });

  it('asks before merging a duplicate', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'), { 'POST /tickets/k1/merge': ticketDetail });
    await userEvent.click(await screen.findByRole('button', { name: 'Merge CD-000002 into this ticket' }));
    expect(calls.some((c) => c.key.includes('merge'))).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Merge tickets' }));
    await waitFor(() => expect(calls.find((c) => c.key === 'POST /tickets/k1/merge')?.body).toEqual({ other: 'k2' }));
  });

  it('shows what the server refused in its own words', async () => {
    openApp('/tickets/k1', user('agent'), {
      'PATCH /tickets/k1': () => ({ status: 400, body: { assignee: ['Choose someone in the Support team.'] } }),
    });
    await userEvent.selectOptions(await screen.findByLabelText('Priority'), 'low');
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose someone in the Support team.');
  });

  it('gives a viewer no controls', async () => {
    openApp('/tickets/k1', user('viewer'));
    await screen.findByRole('heading', { level: 1, name: 'Broken lamp' });
    for (const name of ['Resolve', 'Send answer', /^Merge/]) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
  });
});

describe('contacts and settings', () => {
  it('lets only supervisors and admins merge contacts', async () => {
    const first = openApp('/contacts/c1', user('agent'));
    await screen.findByText('This may be the same person:');
    expect(screen.queryByRole('button', { name: /^Merge/ })).not.toBeInTheDocument();
    first.unmount();
    openApp('/contacts/c1', user('supervisor'));
    expect(await screen.findByRole('button', { name: 'Merge M. Das into Mina Das' })).toBeInTheDocument();
  });

  it('shows supervisors the desk settings without letting them change any', async () => {
    openApp('/settings/desk', user('supervisor'));
    expect(await screen.findByLabelText('Monday opens')).toBeDisabled();
    expect(screen.queryByRole('button', { name: /Save|New|Edit|Delete/ })).not.toBeInTheDocument();
  });

  it('saves only the section that was changed', async () => {
    const { calls } = openApp('/settings/desk', user('admin'), { 'PUT /desk/settings': {} });
    fireEvent.click(await screen.findByLabelText('Saturday'));
    await userEvent.click(screen.getByRole('button', { name: 'Save business hours' }));
    const body = calls.find((c) => c.key === 'PUT /desk/settings')!.body as Record<string, unknown>;
    expect(Object.keys(body).sort()).toEqual(['holidays', 'hours', 'time_zone']);
    expect(body.hours).toEqual({ '0': ['09:00', '18:00'], '5': ['09:00', '18:00'] });
  });

  it('marks the person away', async () => {
    const { calls } = openApp('/dashboard', user('agent'), { 'PUT /desk/availability': { away: true } });
    const toggle = await screen.findByRole('switch', { name: 'Available for new tickets' });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(calls.find((c) => c.key === 'PUT /desk/availability')!.body).toEqual({ away: true });
  });
});

describe('chat widget', () => {
  const message = (id: string, from: string, body: string) => ({ id, from, author: 'Asha', body, created_at: '2026-01-02T10:00:00Z' });
  const chat = { business: 'Bluekite Broadband', ended: false, messages: [message('1', 'visitor', 'Hello?')] };

  /** Lets a test play the server's side of the WebSocket. */
  function sockets() {
    const open: { url: string; onmessage?: (e: { data: string }) => void }[] = [];
    vi.stubGlobal(
      'WebSocket',
      class {
        onmessage?: (e: { data: string }) => void;
        constructor(public url: string) {
          open.push(this);
        }
        close() {}
      },
    );
    return open;
  }

  it('starts a chat, shows a live answer once, and sends the next message', async () => {
    const open = sockets();
    const { calls } = openApp('/widget?desk=abc', null, {
      'POST /public/chat': (body: unknown) =>
        'name' in (body as object)
          ? { status: 201, body: { token: 'secret', ...chat } }
          : { status: 201, body: message('3', 'visitor', (body as { body: string }).body) },
      'GET /public/chat': chat,
      'POST /public/chat/socket': { ticket: 'one-use' },
    });
    await userEvent.type(await screen.findByLabelText(/Your name/), 'Mina');
    await userEvent.type(screen.getByLabelText(/Email/), 'mina@mailbox.in');
    await userEvent.type(screen.getByLabelText(/How can we help/), 'Hello?');
    await userEvent.click(screen.getByRole('button', { name: 'Start chat' }));
    expect(await screen.findByText('Hello?')).toBeInTheDocument();
    expect(calls.find((c) => c.key === 'POST /public/chat')!.body).toMatchObject({ desk: 'abc', website: '', name: 'Mina' });
    await waitFor(() => expect(open).toHaveLength(1));
    expect(open[0].url).toContain('/ws/notifications?ticket=one-use');
    const answer = { data: JSON.stringify({ kind: 'chat_message', message: message('2', 'team', 'Hi Mina') }) };
    act(() => {
      open[0].onmessage!(answer);
      open[0].onmessage!(answer); // the same message twice is shown once
    });
    expect(screen.getAllByText('Hi Mina')).toHaveLength(1);
    await expectAccessible();
    await userEvent.type(screen.getByLabelText('Your message'), 'Thanks{Enter}');
    expect(await screen.findByText('Thanks')).toBeInTheDocument();
    expect(calls.filter((c) => c.key === 'POST /public/chat').at(-1)!.headers).toMatchObject({ 'X-Chat-Token': 'secret' });
  });

  it('carries on after a reload, and starts again when the chat is gone', async () => {
    window.localStorage.setItem('connectdesk-chat-default', 'old');
    openApp('/widget', null, {
      'GET /public/chat': () => ({ status: 404, body: { detail: 'Not found.' } }),
      'POST /public/chat/socket': () => ({ status: 404, body: { detail: 'Not found.' } }),
    });
    expect(await screen.findByRole('button', { name: 'Start chat' })).toBeInTheDocument();
    expect(window.localStorage.getItem('connectdesk-chat-default')).toBeNull();
  });
});

describe('public form and survey', () => {
  it('sends the contact form with what the spam check needs', async () => {
    const { calls } = openApp('/contact', null, { 'POST /public/contact': () => ({ status: 202, body: { detail: 'Thank you.' } }) });
    expect(await screen.findByRole('heading', { level: 1, name: 'Write to Bluekite Broadband' })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Your name/), 'Mina');
    await userEvent.click(screen.getByRole('button', { name: 'Send message' }));
    expect(await screen.findByText('Thank you.')).toBeInTheDocument();
    const body = calls.find((c) => c.key === 'POST /public/contact')!.body as Record<string, unknown>;
    expect(body).toMatchObject({ name: 'Mina', website: '' });
    expect(typeof body.started_at).toBe('number');
  });

  it('sends one rating', async () => {
    const { calls } = openApp('/survey?token=abc', null, { 'POST /public/survey': { detail: 'Thank you for telling us.' } });
    expect(await screen.findByRole('button', { name: 'Send' })).toBeDisabled();
    await userEvent.click(screen.getByRole('radio', { name: '4 Good' }));
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText('Thank you for telling us.')).toBeInTheDocument();
    expect(calls.find((c) => c.key === 'POST /public/survey')!.body).toEqual({ token: 'abc', rating: 4, comment: '' });
  });

  it.each(['used', 'expired', 'invalid'])('explains a link that is %s', async (status) => {
    openApp('/survey?token=abc', null, { 'GET /public/survey': { status } });
    expect(await screen.findByText(/already answered|has expired|does not work/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Send' })).not.toBeInTheDocument();
  });
});

describe('at 390 px', () => {
  it.each(['/dashboard', '/inbox', '/inbox/v1', '/tickets', '/tickets/k1', '/contacts', '/contacts/c1', '/settings/desk'])(
    '%s has one h1, a phone menu and no accessibility faults',
    async (path) => {
      width(390);
      openApp(path, user('admin'));
      await screen.findByRole('heading', { level: 1 });
      await waitFor(() => expect(screen.queryByText(/^Loading/)).not.toBeInTheDocument());
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
      expect(screen.getByRole('button', { name: 'Open menu' })).toBeInTheDocument();
      await expectAccessible();
    },
  );

  it('shows the conversation alone, with a way back to the filtered list', async () => {
    width(390);
    openApp('/inbox/v1?view=mine', user('agent'));
    await screen.findByRole('heading', { level: 1, name: 'Broken lamp' });
    expect(screen.queryByRole('list', { name: 'Conversations' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Inbox' })).toHaveAttribute('href', '/inbox?view=mine');
  });
});
