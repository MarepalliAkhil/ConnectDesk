import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { APP_PAGES } from './App';
import { pushToast } from './lib/toasts';
import { canVisit, navFor } from './lib/policy';
import { brand, roles } from './lib/product';
import { expectAccessible, openApp, user } from './test/app';

const [top] = roles;
const bottom = roles[roles.length - 1];
const width = (px: number) => Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: px });
const h1 = () => screen.findByRole('heading', { level: 1 });

beforeEach(() => width(1280));

describe('pages', () => {
  it.each([
    '/',
    '/login',
    '/register',
    '/forgot-password',
    '/reset-password',
    '/invite',
    '/for-recruiters',
    '/terms',
    '/privacy',
    '/contact',
    '/widget',
    '/survey?token=t',
    '/nope',
  ])('public page %s has one h1 and no accessibility faults', async (path) => {
    openApp(path, null);
    await h1();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    await expectAccessible();
  });

  it.each(APP_PAGES.map((p) => p.path))('%s works for the top role and has no accessibility faults', async (path) => {
    openApp(path, user(top));
    await h1();
    await waitFor(() => expect(screen.queryByText(/^Loading/)).not.toBeInTheDocument());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await expectAccessible();
  });

  it('sends visitors to sign in, and people without the right to their dashboard', async () => {
    const first = openApp('/audit?page=2', null);
    expect(await h1()).toHaveTextContent('Sign in');
    first.unmount();
    const blocked = APP_PAGES.find((p) => !canVisit(p.path, bottom))!;
    openApp(blocked.path, user(bottom));
    expect(await h1()).toHaveTextContent('Hello, Asha');
  });

  it.each(roles)('shows %s exactly the pages of their role', async (role) => {
    openApp(brand.home, user(role));
    const menu = await screen.findByRole('navigation', { name: 'Main' });
    expect(
      within(menu)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(navFor(role).map((item) => item.label));
  });

  it('has a phone menu with sign in, that Escape closes', async () => {
    width(390);
    openApp('/', null);
    const toggle = await screen.findByRole('button', { name: 'Open menu' });
    await userEvent.click(toggle);
    const menu = screen.getByRole('dialog', { name: 'Menu' });
    expect(within(menu).getByRole('link', { name: 'Sign in' })).toBeInTheDocument();
    await expectAccessible();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(toggle).toHaveFocus();
  });
});

describe('sign-in', () => {
  it('returns to the page the person wanted', async () => {
    openApp('/notes', null, { 'POST /auth/login': { user: user(bottom) } });
    await userEvent.type(await screen.findByLabelText(/Email/), 'asha@acme.test');
    await userEvent.type(screen.getByLabelText(/Password/), 'a long password');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    // Checked inside waitFor: on a slow computer the page can render its heading again right after
    // signing in, so a heading found a moment earlier may already have been replaced by the same one.
    await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: 'Notes' })).toBeInTheDocument());
  });

  it('shows what the server refused', async () => {
    openApp('/login', null, { 'POST /auth/login': () => ({ status: 401, body: { detail: 'Invalid email or password.' } }) });
    await userEvent.type(await screen.findByLabelText(/Email/), 'asha@acme.test');
    await userEvent.type(screen.getByLabelText(/Password/), 'wrong');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password.');
  });

  it('checks the registration form before sending it', async () => {
    const { calls } = openApp('/register', null);
    await userEvent.click(await screen.findByRole('button', { name: 'Create account' }));
    expect(screen.getByText('Use at least 10 characters.')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /auth/register')).toBe(false);
  });

  it('offers demo sign-in only when the server does', async () => {
    const accounts = [{ role: bottom, label: 'Viewer', description: 'Reading only', ready: true }];
    const { calls } = openApp('/login', null, {
      'GET /demo/config': { demo_login: true, accounts },
      'POST /auth/demo-login': { user: user(bottom) },
    });
    await userEvent.click(await screen.findByRole('button', { name: /Continue as Viewer/ }));
    expect(await h1()).toHaveTextContent('Hello, Asha');
    expect(calls.find((c) => c.key === 'POST /auth/demo-login')!.body).toEqual({ role: bottom });
  });

  it('joins with an invite', async () => {
    const { calls } = openApp('/invite?token=abc', null, {
      'GET /auth/invite': { status: 'ok', organisation: 'Acme', email: 'n@x.test', role_label: 'Member', has_account: false },
      'POST /auth/invite/accept': { user: user(bottom) },
    });
    await userEvent.type(await screen.findByLabelText(/Your name/), 'Nila');
    await userEvent.type(screen.getByLabelText(/Choose a password/), 'a long password');
    await userEvent.click(screen.getByRole('button', { name: 'Join' }));
    expect(await h1()).toHaveTextContent('Hello');
    expect(calls.find((c) => c.key === 'POST /auth/invite/accept')!.body).toEqual({
      token: 'abc',
      full_name: 'Nila',
      password: 'a long password',
    });
  });
});

describe('working in an organisation', () => {
  const note = {
    ...{ id: 'n1', title: 'Plan', body: 'Text', pinned: true, author: 'Asha Rao', attachment: null },
    ...{ created_at: '2026-01-01T10:00:00Z', updated_at: '2026-01-01T10:00:00Z', can_edit: true },
  };
  const list = { count: 1, next: null, previous: null, results: [note] };

  it('writes a note, naming the organisation it is for', async () => {
    const { calls } = openApp('/notes', user(top), { 'POST /notes': note });
    await userEvent.click(await screen.findByRole('button', { name: 'New note' }));
    await userEvent.type(screen.getByLabelText(/Title/), 'Plan');
    await expectAccessible();
    await userEvent.click(screen.getByRole('button', { name: 'Save note' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'New note' })).not.toBeInTheDocument());
    const call = calls.find((c) => c.key === 'POST /notes')!;
    expect(call.body).toMatchObject({ title: 'Plan' });
    expect(call.headers).toMatchObject({ 'X-Org': 'o1', 'X-CSRFToken': 'token' });
  });

  it('asks before deleting', async () => {
    const { calls } = openApp('/notes', user(top), { 'GET /notes': list, 'DELETE /notes/n1': () => ({ status: 204 }) });
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Plan' }));
    expect(calls.some((c) => c.key.startsWith('DELETE'))).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Delete note' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'DELETE /notes/n1')).toBe(true));
  });

  it('offers readers nothing they may not do', async () => {
    openApp('/notes', user(bottom), { 'GET /notes': { ...list, results: [{ ...note, can_edit: false }] } });
    await screen.findByRole('heading', { name: 'Plan' });
    expect(screen.queryByRole('button', { name: /note|Plan/ })).not.toBeInTheDocument();
  });

  it('asks for a reload when another tab switched organisation', async () => {
    openApp('/notes', user(top), { 'GET /notes': () => ({ status: 409, body: { detail: 'x', code: 'org_changed' } }) });
    expect(await screen.findByRole('dialog', { name: /switched organisation/ })).toBeInTheDocument();
  });

  it('shows a live notification as a toast', async () => {
    openApp('/notes', user(top));
    await screen.findByRole('heading', { level: 1, name: 'Notes' });
    act(() => pushToast({ id: '1', title: 'Ravi pinned a note', body: 'Plan', link: '/notes' }));
    expect(screen.getByTestId('live-toast')).toHaveTextContent('Ravi pinned a note');
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss: Ravi pinned a note' }));
    expect(screen.queryByTestId('live-toast')).not.toBeInTheDocument();
  });
});

describe('the assistant', () => {
  const consent = { accepted: false, version: '1', accepted_at: null, notice: 'Uses an AI service.' };
  const stream = (...events: object[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');

  it('asks for consent, then changes nothing until the person confirms', async () => {
    let accepted = false;
    const proposal = { id: 'p1', tool: 'create_note', summary: 'Create the note “Plan”', status: 'pending', expires_at: '', result: null };
    const { calls } = openApp('/notes', user(top), {
      'GET /ai/status': () => ({ body: { available: true, consent: { ...consent, accepted } } }),
      'POST /ai/consent': () => {
        accepted = true;
        return { body: {} };
      },
      'POST /ai/chat': () => ({
        body: stream(
          { type: 'meta', agent: 'workspace', ai: true },
          { type: 'text', delta: 'Here is ' },
          { type: 'proposal', proposal },
          { type: 'done', answer: 'Here is a card.', agent: 'workspace', outcome: 'ok', ai_generated: true },
        ),
      }),
      'POST /ai/proposals/p1/confirm': { ...proposal, status: 'done', result: { summary: 'Created “Plan”.' } },
    });
    await userEvent.click(await screen.findByRole('button', { name: `Ask ${brand.assistant.name}` }));
    await userEvent.click(await screen.findByRole('button', { name: /I understand/ }));
    await userEvent.type(await screen.findByLabelText('Your question'), 'write a note');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText('Here is a card.')).toBeInTheDocument();
    const card = screen.getByRole('group', { name: 'Proposed change' });
    expect(calls.some((c) => c.key.includes('proposals'))).toBe(false);
    await expectAccessible();
    await userEvent.click(within(card).getByRole('button', { name: 'Confirm' }));
    expect(await within(card).findByText('Created “Plan”.')).toBeInTheDocument();
  });

  it('points to pages when AI is off', async () => {
    const reply = { answer: 'This page should help:', links: [{ label: 'Notes', link: '/notes' }] };
    openApp('/profile', user(bottom), { 'POST /ai/chat': () => ({ body: stream({ type: 'basic', reason: 'off', reply }) }) });
    await userEvent.click(await screen.findByRole('button', { name: `Ask ${brand.assistant.name}` }));
    await userEvent.type(await screen.findByLabelText('Your question'), 'notes{Enter}');
    expect(await screen.findByText('This page should help:')).toBeInTheDocument();
  });
});
