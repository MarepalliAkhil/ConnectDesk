import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { parseMarkdown } from './lib/deskai';
import { expectAccessible, openApp, user } from './test/app';
import { callDetail, leadDetail, phone } from './test/calls';
import { ticketDetail } from './test/desk';
import { assist, deskAiSettings, review, triage } from './test/deskai';

const width = (px: number) => Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: px });
beforeEach(() => width(1280));

const sent = (calls: { key: string; body: unknown }[], key: string) => calls.filter((c) => c.key === key).at(-1)?.body;
const writes = (calls: { key: string }[]) => calls.filter((c) => !c.key.startsWith('GET ')).map((c) => c.key);
const panel = () => screen.findByRole('region', { name: 'Desk AI assist' });
const card = {
  id: 'd1',
  tool: 'desk_notify_supervisor',
  summary: 'Tell the supervisors that “Broken lamp” may escalate.',
  status: 'pending',
  expires_at: '',
  result: null,
};

describe('assist panel on a ticket', () => {
  it('summarises, shows the mood and risk, and inserts a reply only on click, never sending it', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'));
    const box = await panel();
    expect(await within(box).findByText(/a customer since January 2026/)).toBeInTheDocument();
    expect(within(box).getByRole('link', { name: 'CD-000002' })).toHaveAttribute('href', '/tickets/k2');
    expect(within(box).getByText('Frustrated')).toBeInTheDocument();
    expect(within(box).getByText('“Third time I write about this.”')).toBeInTheDocument();
    expect(within(box).getByText('Risk of escalation')).toBeInTheDocument();
    expect(
      within(within(box).getByRole('list', { name: 'Suggested replies' })).getByRole('link', { name: 'Resetting your router' }),
    ).toHaveAttribute('href', '/kb/a1');
    expect(within(box).getByText(/Fill in before sending: \[confirm the visit time\]/)).toBeInTheDocument();
    expect(within(box).getByText(/AI suggests, humans decide/)).toBeInTheDocument();
    await expectAccessible();
    // Opening the panel changed nothing.
    expect(writes(calls)).not.toContain('POST /tickets/k1/reply');
    await userEvent.click(within(box).getByRole('button', { name: 'Insert reply 1 into your answer' }));
    expect(screen.getByLabelText('Your answer')).toHaveValue(assist.replies.options[0].text);
    expect(screen.getByText(/Suggested by Desk AI/)).toBeInTheDocument();
    await waitFor(() => expect(sent(calls, 'POST /desk-ai/feedback')).toEqual({ suggestion: 's1', accepted: true }));
    expect(writes(calls).filter((k) => k !== 'POST /desk-ai/feedback' && k !== 'POST /realtime/ticket')).toEqual([]);
  });

  it('asks again in another tone', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'), {
      'GET /desk-ai/assist/conversations/v1': assist,
    });
    const box = await panel();
    await within(box).findByText(/a customer since/);
    await userEvent.click(within(box).getByLabelText('Formal'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('/desk-ai/assist/conversations/v1?tone=formal'))).toBe(true));
  });

  it('prepares a next step as a card that does nothing until confirmed', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'), {
      'POST /desk-ai/cards': card,
      'POST /desk-ai/cards/d1/confirm': { ...card, status: 'done', result: { summary: 'Told 2 supervisors.' } },
    });
    const box = await panel();
    await userEvent.click(await within(box).findByRole('button', { name: 'Prepare: Tell a supervisor' }));
    expect(sent(calls, 'POST /desk-ai/cards')).toEqual({ kind: 'notify_supervisor', conversation: 'v1' });
    const proposal = await within(box).findByRole('group', { name: 'Proposed action' });
    expect(within(proposal).getByText('Waiting for you')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /desk-ai/cards/d1/confirm')).toBe(false);
    await userEvent.click(within(proposal).getByRole('button', { name: 'Confirm' }));
    expect(await within(proposal).findByText('Told 2 supervisors.')).toBeInTheDocument();
  });

  it('is not shown to a viewer, nor when the feature is switched off', async () => {
    const first = openApp('/tickets/k1', user('viewer'));
    await screen.findByRole('heading', { level: 1, name: 'Broken lamp' });
    expect(screen.queryByRole('region', { name: 'Desk AI assist' })).not.toBeInTheDocument();
    expect(first.calls.some((c) => c.key.startsWith('GET /desk-ai'))).toBe(false);
    first.unmount();
    openApp('/tickets/k1', user('agent'), {
      'GET /desk-ai/assist/conversations/v1': () => ({ status: 404, body: { detail: 'Not found.' } }),
    });
    await screen.findByRole('heading', { level: 1, name: 'Broken lamp' });
    await waitFor(() => expect(screen.queryByText('Reading the conversation')).not.toBeInTheDocument());
    expect(screen.queryByRole('region', { name: 'Desk AI assist' })).not.toBeInTheDocument();
  });

  it('offers a help article from a solved ticket, as a card', async () => {
    const { calls } = openApp('/tickets/k1', user('supervisor'), {
      'GET /tickets/k1': { ...ticketDetail, status: 'resolved', status_label: 'Resolved' },
      'POST /kb/suggest': { ...card, id: 'd2', tool: 'kb_create_draft', summary: 'Create a draft article “Broken lamp”.' },
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Suggest an article' }));
    expect(sent(calls, 'POST /kb/suggest')).toEqual({ ticket: 'k1' });
    expect(await screen.findByText('Create a draft article “Broken lamp”.')).toBeInTheDocument();
  });
});

describe('assist panel on a chat', () => {
  it('inserts into the chat composer', async () => {
    openApp('/inbox/v1', user('agent'));
    const box = await panel();
    await userEvent.click(await within(box).findByRole('button', { name: 'Insert reply 2 into your answer' }));
    expect(screen.getByLabelText('Your answer')).toHaveValue(assist.replies.options[1].text);
  });
});

describe('assist during a call', () => {
  it('shows a running summary while talking, and suggests a wrap-up the agent can accept and edit', async () => {
    const talking = phone({ state: 'on_call', call: callDetail({ status: 'active', talk_seconds: 30 }) });
    const ended = callDetail({ status: 'ended', result: 'answered', result_label: 'Answered', talk_seconds: 65 });
    let now = talking;
    const { calls } = openApp('/tickets', user('agent'), {
      'GET /phone/me': () => ({ body: now }),
      'POST /phone/calls/p1/end': () => {
        now = phone({ state: 'wrap_up', wrap_up_left: 30, to_wrap_up: ended });
        return { body: now };
      },
      'POST /phone/calls/p1/wrap-up': { ticket: null },
    });
    const phoneBox = await screen.findByRole('region', { name: 'Phone' });
    const live = await within(phoneBox).findByRole('region', { name: 'Desk AI during the call' });
    expect(within(live).getByText('The caller says: My bill is wrong.')).toBeInTheDocument();
    expect(within(live).getByText(/Built from the sample transcript/)).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(within(phoneBox).getByRole('button', { name: 'End call' }));
    const suggestion = await within(phoneBox).findByRole('group', { name: 'Suggested wrap-up' });
    expect(within(phoneBox).getByLabelText(/Disposition/)).toHaveValue('');
    await userEvent.click(within(suggestion).getByRole('button', { name: 'Use suggestion' }));
    expect(within(phoneBox).getByLabelText(/Disposition/)).toHaveValue('resolved');
    const notes = within(phoneBox).getByLabelText('Call notes');
    expect(notes).toHaveValue('Caller: bill wrong. Result: resolved.');
    await userEvent.type(notes, ' Checked.');
    await userEvent.click(within(phoneBox).getByRole('button', { name: 'Save and finish' }));
    await waitFor(() =>
      expect(sent(calls, 'POST /phone/calls/p1/wrap-up')).toEqual({
        disposition: 'resolved',
        notes: 'Caller: bill wrong. Result: resolved. Checked.',
      }),
    );
  });
});

describe('smart triage', () => {
  it('pre-ticks confident fields but sends only what the agent confirms', async () => {
    let now = triage;
    const { calls } = openApp('/tickets/k1', user('agent'), {
      'GET /triage/v1': () => ({ body: { triage: now } }),
      'POST /triage/v1': () => {
        now = { ...triage, status: 'confirmed' };
        return { body: { triage: now } };
      },
    });
    const box = await screen.findByRole('region', { name: 'Smart triage' });
    const category = await within(box).findByRole('checkbox', { name: /Category: Damaged item/ });
    expect(category).toBeChecked();
    expect(within(box).queryByRole('checkbox', { name: /Priority/ })).not.toBeInTheDocument(); // already high
    expect(within(box).queryByRole('checkbox', { name: /Team/ })).not.toBeInTheDocument(); // already Support
    await userEvent.click(within(box).getByRole('checkbox', { name: /Tags/ }));
    expect(calls.some((c) => c.key === 'POST /triage/v1')).toBe(false);
    await userEvent.click(within(box).getByRole('button', { name: 'Confirm selected' }));
    await waitFor(() => expect(sent(calls, 'POST /triage/v1')).toEqual({ accept: { category: 'damaged' } }));
    expect(await within(box).findByText('A person confirmed this triage.')).toBeInTheDocument();
  });

  it('flags a duplicate and prepares a merge card; dismisses too', async () => {
    const { calls } = openApp('/tickets/k1', user('agent'), {
      'POST /desk-ai/cards': { ...card, id: 'd3', tool: 'desk_merge', summary: 'Merge this ticket into CD-000002.' },
      'POST /triage/v1': { triage: { ...triage, status: 'dismissed' } },
    });
    const box = await screen.findByRole('region', { name: 'Smart triage' });
    expect(await within(box).findByText(/This looks like ticket/)).toHaveTextContent(
      'This looks like ticket CD-000002 from the same customer.',
    );
    await userEvent.click(within(box).getByRole('button', { name: 'Prepare a merge' }));
    expect(sent(calls, 'POST /desk-ai/cards')).toEqual({ kind: 'merge', conversation: 'v1' });
    expect(await within(box).findByText('Merge this ticket into CD-000002.')).toBeInTheDocument();
    await userEvent.click(within(box).getByRole('button', { name: 'Dismiss' }));
    await waitFor(() => expect(sent(calls, 'POST /triage/v1')).toEqual({ dismiss: true }));
  });

  it('lists the unsure ones in the triage queue', async () => {
    const { calls } = openApp('/triage', user('supervisor'));
    const queue = await screen.findByRole('list', { name: 'Triage queue' });
    expect(await within(queue).findByRole('link', { name: 'Broken lamp' })).toHaveAttribute('href', '/inbox/v1');
    expect(within(queue).getByText('45% sure')).toBeInTheDocument();
    expect(screen.getByText(/under 50% confidence wait here/)).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(screen.getByLabelText(/Show every pending suggestion/));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/triage?all=1'))).toBe(true));
  });

  it('shows a viewer the suggestion without the buttons', async () => {
    openApp('/triage', user('viewer'));
    const queue = await screen.findByRole('list', { name: 'Triage queue' });
    expect((await within(queue).findAllByRole('checkbox'))[0]).toBeDisabled();
    expect(within(queue).queryByRole('button', { name: 'Confirm selected' })).not.toBeInTheDocument();
  });
});

describe('quality', () => {
  it('lets a supervisor edit the AI pre-score and finalise it after confirming', async () => {
    const { calls } = openApp('/qa/r1', user('supervisor'), {
      'PATCH /qa/reviews/r1': (body: unknown) => ({
        body: { ...review, status: (body as { finalise?: boolean }).finalise ? 'final' : 'draft' },
      }),
    });
    expect(await screen.findByText('“Hello, my name is Asha.”')).toBeInTheDocument();
    expect(screen.getByText(/AI said 0 \/ 2:/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Score for Empathy'), '1');
    expect(screen.getByText('75 / 100')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Feedback for the agent'), 'Say sorry first.');
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Finalise' }));
    const dialog = await screen.findByRole('dialog', { name: 'Finalise this review?' });
    expect(calls.some((c) => c.key === 'PATCH /qa/reviews/r1')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Finalise' }));
    await waitFor(() =>
      expect(sent(calls, 'PATCH /qa/reviews/r1')).toEqual({
        scores: { greeting: 2, empathy: 1 },
        feedback: 'Say sorry first.',
        finalise: true,
      }),
    );
  });

  it('shows an agent only their final scores, read-only', async () => {
    const final = { ...review, status: 'final', feedback: 'Well done.' };
    const { calls } = openApp('/qa', user('agent'), { 'GET /qa/reviews': { count: 1, next: null, previous: null, results: [final] } });
    expect(await screen.findByRole('link', { name: 'Call with Mina Das' })).toBeInTheDocument();
    expect(calls.find((c) => c.key === 'GET /qa/reviews')!.url).toContain('status=final');
    expect(screen.queryByRole('button', { name: 'Dashboard' })).not.toBeInTheDocument();
    expect(calls.some((c) => c.key === 'GET /qa/candidates')).toBe(false);
  });

  it('a final review cannot be edited', async () => {
    openApp('/qa/r1', user('agent'), { 'GET /qa/reviews/r1': { ...review, status: 'final', feedback: 'Well done.' } });
    expect(await screen.findByText('Well done.')).toBeInTheDocument();
    expect(screen.queryByLabelText('Score for Empathy')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
  });

  it('has a dashboard with charts and the items to coach', async () => {
    openApp('/qa?tab=dashboard', user('supervisor'));
    expect(await screen.findByRole('heading', { name: 'Score per item' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Average score per week' })).toBeInTheDocument();
    expect(screen.getByText(/30% of the possible points/)).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Asha Rao 3 72 \/ 100/ })).toBeInTheDocument();
    await expectAccessible();
  });

  it('pre-scores a call on request', async () => {
    const { calls } = openApp('/qa', user('supervisor'), { 'POST /qa/reviews': review });
    await userEvent.click(await screen.findByRole('button', { name: 'Pre-score Call with Mina Das' }));
    expect(sent(calls, 'POST /qa/reviews')).toEqual({ call: 'p1' });
    expect(await screen.findByLabelText('Score for Greeting')).toBeInTheDocument();
  });
});

describe('insights', () => {
  it('shows spikes, contact reasons, deflection, acceptance and AI cost', async () => {
    openApp('/insights', user('supervisor'));
    expect(await screen.findByText('Spike: “router not connecting” up 7x today')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Top contact reasons, last 7 days' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'AI cost per day (INR)' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /10 conversations asked what/ })).toHaveAttribute('href', '/kb/a1');
    expect(screen.getByRole('row', { name: /Agent assist 37 21 57%/ })).toBeInTheDocument();
    await expectAccessible();
  });
});

describe('knowledge base and help centre', () => {
  it('renders markdown as text, never as HTML', async () => {
    openApp('/kb/a1', user('agent'));
    expect(await screen.findByRole('heading', { level: 2, name: 'Steps' })).toBeInTheDocument();
    expect(screen.getByText('off').tagName).toBe('STRONG');
    expect(document.querySelector('main script, [role="main"] script')).toBeNull();
    expect(screen.getByText('<script>alert(1)</script>')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Edit/ })).not.toBeInTheDocument();
    await expectAccessible();
  });

  it('lets a supervisor write an article', async () => {
    const { calls } = openApp('/kb', user('supervisor'), { 'POST /kb': { id: 'a9', title: 'New one' } });
    await userEvent.click(await screen.findByRole('button', { name: 'New article' }));
    const dialog = await screen.findByRole('dialog', { name: 'New article' });
    await userEvent.type(within(dialog).getByLabelText(/Title/), 'Router lights');
    await userEvent.type(within(dialog).getByLabelText(/^Article/), 'Look at the lights.');
    await userEvent.selectOptions(within(dialog).getByLabelText('Who sees it'), 'public');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save article' }));
    await waitFor(() =>
      expect(sent(calls, 'POST /kb')).toEqual({
        ...{ title: 'Router lights', body: 'Look at the lights.', category: '', tags: [], status: 'draft', visibility: 'public' },
      }),
    );
  });

  it('has a public help centre with search, for visitors', async () => {
    const { calls } = openApp('/help?desk=demo-bluekite', null);
    expect(await screen.findByRole('heading', { level: 1, name: 'Bluekite Broadband help centre' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Resetting your router' })).toHaveAttribute(
      'href',
      '/help/resetting-your-router?desk=demo-bluekite',
    );
    await expectAccessible();
    await userEvent.type(screen.getByLabelText('Search the help centre'), 'router');
    await waitFor(() => expect(calls.some((c) => c.url.includes('/public/help?desk=demo-bluekite&q=router'))).toBe(true));
    await userEvent.click(screen.getByRole('link', { name: 'Resetting your router' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Resetting your router' })).toBeInTheDocument();
  });

  it('parses headings, lists and paragraphs', () => {
    expect(parseMarkdown('## Hi\n\nOne\ntwo\n\n- a\n- b\n1. c')).toEqual([
      { kind: 'h', level: 2, text: 'Hi' },
      { kind: 'p', text: 'One two' },
      { kind: 'ul', items: ['a', 'b'] },
      { kind: 'ol', items: ['c'] },
    ]);
  });
});

describe('sales coaching', () => {
  it('shows the lead score with its reasons, and objection tips for a call', async () => {
    openApp('/leads/l1', user('sales_rep'), {
      'GET /leads/l1': { ...leadDetail, attempts: [{ ...leadDetail.attempts[0], outcome: 'interested', talk_seconds: 95 }] },
    });
    expect(await screen.findByRole('list', { name: 'Why this score' })).toHaveTextContent('Asked for pricing twice+25');
    await userEvent.click(screen.getByRole('button', { name: 'Objections and follow-up' }));
    const tips = await screen.findByRole('region', { name: 'Sales coaching' });
    expect(within(tips).getByText('Price')).toBeInTheDocument();
    expect(within(tips).getByText('Ask what they compare it with.')).toBeInTheDocument();
    expect(within(tips).getByText(/\[confirm the date and time\]/)).toBeInTheDocument();
    await expectAccessible();
  });

  it('orders leads by score', async () => {
    const { calls } = openApp('/leads', user('sales_rep'));
    expect(await screen.findByText('45')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Order'), 'score');
    await waitFor(() => expect(calls.some((c) => c.url.includes('sort=score'))).toBe(true));
  });

  it('lets a supervisor edit the objection playbook', async () => {
    const { calls } = openApp('/settings/sales', user('supervisor'), { 'PUT /sales/playbook': { items: [] } });
    const answer = await screen.findByLabelText('Suggested answer to price');
    await userEvent.clear(answer);
    await userEvent.type(answer, 'Show the value.');
    await userEvent.click(screen.getByRole('button', { name: 'Save playbook' }));
    await waitFor(() =>
      expect(sent(calls, 'PUT /sales/playbook')).toEqual({
        items: [{ key: 'price', label: 'Price', keywords: ['expensive'], response: 'Show the value.' }],
      }),
    );
  });
});

describe('saved views', () => {
  it('saves the current filters under a name, pinned, and applies a saved view', async () => {
    const view = { id: 'w1', name: 'My chats', filters: { channel: 'chat' }, pinned: true, team: null, owner: 'Asha Rao', mine: true };
    const { calls } = openApp('/inbox?channel=email', user('agent'), {
      'GET /inbox/views': { results: [view] },
      'POST /inbox/views': view,
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Save this view' }));
    await userEvent.type(screen.getByLabelText('Name of the view'), 'Email');
    await userEvent.click(screen.getByRole('button', { name: 'Save view' }));
    await waitFor(() => expect(sent(calls, 'POST /inbox/views')).toEqual({ name: 'Email', filters: { channel: 'email' }, pinned: true }));
    await userEvent.click(screen.getByRole('button', { name: 'My chats' }));
    await waitFor(() => expect(calls.filter((c) => c.key === 'GET /inbox').at(-1)!.url).toContain('channel=chat'));
    expect(screen.queryByLabelText('Share My chats with')).not.toBeInTheDocument(); // agents keep views private
  });

  it('lets a supervisor share a view with a team', async () => {
    const view = { id: 'w1', name: 'Urgent', filters: { priority: 'urgent' }, pinned: false, team: null, owner: 'Asha Rao', mine: true };
    const { calls } = openApp('/inbox', user('supervisor'), {
      'GET /inbox/views': { results: [view] },
      'POST /inbox/views/w1/share': view,
    });
    await userEvent.click(await screen.findByText('Edit my views'));
    await screen.findByRole('option', { name: 'Support' });
    await userEvent.selectOptions(screen.getByLabelText('Share Urgent with'), 't1');
    await waitFor(() => expect(sent(calls, 'POST /inbox/views/w1/share')).toEqual({ team: 't1' }));
  });
});

describe('Desk AI settings', () => {
  it('states the golden rules and saves features, provider and thresholds', async () => {
    const { calls } = openApp('/settings/ai-desk', user('admin'), {
      'PUT /desk-ai/settings': (body: unknown) => ({ body: { ...deskAiSettings, ...(body as object) } }),
    });
    expect(await screen.findByRole('list', { name: 'Golden rules of Desk AI' })).toHaveTextContent('AI suggests, humans decide.');
    await userEvent.click(await screen.findByLabelText('Insights'));
    await userEvent.selectOptions(screen.getByLabelText('Where suggestions come from'), 'rules');
    await userEvent.click(screen.getByLabelText('Apply category and tags by themselves'));
    expect(screen.getByText(/never priority, team or closing anything/)).toBeInTheDocument();
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    await waitFor(() =>
      expect(sent(calls, 'PUT /desk-ai/settings')).toMatchObject({
        features: { insights: false, assist: true },
        provider: 'rules',
        auto_apply: true,
        preselect_at: 70,
        queue_below: 50,
      }),
    );
  });
});

describe('Desk AI at 390 px', () => {
  it.each(['/tickets/k1', '/inbox/v1', '/triage', '/kb', '/qa', '/qa/r1', '/insights', '/settings/ai-desk', '/leads/l1'])(
    '%s has one h1 and no accessibility faults',
    async (path) => {
      width(390);
      openApp(path, user('admin'));
      await screen.findByRole('heading', { level: 1 });
      await waitFor(() => expect(screen.queryByText(/^Loading|^Reading/)).not.toBeInTheDocument());
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
      await expectAccessible();
    },
  );
});

describe('Day 4 additions', () => {
  it('lists the relevant articles beside the ticket', async () => {
    openApp('/tickets/k1', user('agent'));
    const box = await panel();
    const list = await within(box).findByRole('list', { name: 'Relevant articles' });
    expect(within(list).getByRole('link', { name: 'Resetting your router' })).toHaveAttribute('href', '/kb/a1');
    expect(within(list).getByText('80% of the words match')).toBeInTheDocument();
    expect(within(list).getByText('Switch the router off at the wall.')).toBeInTheDocument();
  });

  it('shows trends on insights: conversations per day and this week against the week before', async () => {
    openApp('/insights', user('supervisor'));
    expect(await screen.findByRole('heading', { name: 'New conversations per day, last 14 days' })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Connection or outage 19 4 Up 15/ })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Billing and payments 8 9 Down 1/ })).toBeInTheDocument();
    await expectAccessible();
  });

  it('links a ticket review to its ticket', async () => {
    openApp('/qa/r1', user('supervisor'), {
      'GET /qa/reviews/r1': {
        ...review,
        kind: 'conversation',
        title: 'CD-000001 · Broken lamp',
        ticket: { id: 'k1', number: 'CD-000001' },
      },
    });
    expect(await screen.findByRole('link', { name: 'CD-000001' })).toHaveAttribute('href', '/tickets/k1');
  });

  it('renames a saved view and gives it the current filters', async () => {
    const view = { id: 'w1', name: 'Chats', filters: { channel: 'chat' }, pinned: false, team: null, owner: 'Asha Rao', mine: true };
    const { calls } = openApp('/inbox?channel=email', user('agent'), {
      'GET /inbox/views': { results: [view] },
      'PATCH /inbox/views/w1': view,
    });
    await userEvent.click(await screen.findByText('Edit my views'));
    await userEvent.click(screen.getByRole('button', { name: 'Rename Chats' }));
    const name = screen.getByLabelText('New name for Chats');
    await userEvent.clear(name);
    await userEvent.type(name, 'My chats');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(sent(calls, 'PATCH /inbox/views/w1')).toEqual({ name: 'My chats' }));
    await userEvent.click(screen.getByRole('button', { name: 'Use the current filters for Chats' }));
    await waitFor(() => expect(sent(calls, 'PATCH /inbox/views/w1')).toEqual({ filters: { channel: 'email' } }));
  });
});
