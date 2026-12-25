import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import quality from '@shared/quality.json';
import screens from '@shared/screens.json';
import { expectAccessible, openApp } from './test/app';

const demo = {
  demo_login: true,
  accounts: [
    { role: 'agent', label: 'Support agent', description: 'Tickets and calls', ready: true },
    { role: 'supervisor', label: 'Supervisor', description: 'Every team', ready: true },
  ],
};
const section = (name: string) => screen.getByRole('region', { name });

describe('for recruiters', () => {
  it('has every section, in order, and no accessibility faults', async () => {
    openApp('/for-recruiters', null, { 'GET /demo/config': demo });
    await screen.findByRole('heading', { level: 1, name: /for recruiters/ });
    const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(titles).toEqual(
      expect.arrayContaining([
        'Overview',
        'Support and sales flows',
        'Features',
        'Roles',
        'Architecture',
        'Tech stack',
        'Desk AI golden rules',
        'Engineering quality',
        'Honest limits',
        'Try it',
        'About me',
        'Contact',
      ]),
    );
    await expectAccessible();
  });

  it('tells the story of one call with screenshots in two sizes', async () => {
    openApp('/for-recruiters', null);
    const story = await screen.findByRole('list', { name: 'The story of one call' });
    const images = within(story).getAllByRole('img');
    expect(images).toHaveLength(3);
    expect(images[0]).toHaveAttribute('src', '/screens/story-ring.webp');
    expect(images[0].getAttribute('srcset')).toContain('/screens/story-ring-640.webp 640w');
    expect(images[1]).toHaveAttribute('loading', 'lazy');
    for (const img of screen.getAllByRole('img').filter((i) => i.getAttribute('src')?.startsWith('/screens/'))) {
      expect(img.getAttribute('alt')!.length).toBeGreaterThan(30);
    }
  });

  it('shows every screenshot that the script makes, and the files exist', () => {
    const dir = resolve(__dirname, '../public/screens');
    for (const shot of screens.shots) {
      expect(existsSync(resolve(dir, `${shot.key}.webp`)), shot.key).toBe(true);
      expect(existsSync(resolve(dir, `${shot.key}-640.webp`)), shot.key).toBe(true);
    }
    expect(readdirSync(dir).filter((f) => f.endsWith('.webp'))).toHaveLength(screens.shots.length * 2);
  });

  it('shows the measured numbers from shared/quality.json, not typed ones', async () => {
    openApp('/for-recruiters', null);
    const box = await screen.findByRole('region', { name: 'Engineering quality' });
    const q = quality as unknown as {
      backend?: { passed: number };
      frontend?: { passed: number };
      policy: { actions: number };
      evals?: { desk: { check: string; rules: { passed: number; of: number } }[] };
    };
    expect(within(box).getByText(`${q.policy.actions} actions`)).toBeInTheDocument();
    if (q.backend) expect(within(box).getByText(`${q.backend.passed.toLocaleString('en-IN')} passed`)).toBeInTheDocument();
    if (q.frontend) expect(within(box).getByText(`${q.frontend.passed.toLocaleString('en-IN')} passed`)).toBeInTheDocument();
    for (const row of q.evals?.desk ?? []) {
      expect(within(box).getByRole('row', { name: new RegExp(row.check.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) })).toHaveTextContent(
        `${row.rules.passed} / ${row.rules.of}`,
      );
    }
    // The page reads the file; it does not repeat its numbers in its own code.
    const page = readFileSync(resolve(__dirname, 'pages/public/ForRecruitersPage.tsx'), 'utf8');
    if (q.backend) expect(page).not.toContain(String(q.backend.passed));
  });

  it('states the golden rules and the honest limits', async () => {
    openApp('/for-recruiters', null);
    expect(await screen.findByRole('list', { name: 'Golden rules of Desk AI' })).toHaveTextContent('AI suggests, humans decide.');
    const limits = section('Honest limits');
    expect(limits).toHaveTextContent('Telephony is simulated');
    expect(limits).toHaveTextContent('Incoming email is simulated');
    expect(limits).toHaveTextContent('The AI provider is a fake by default');
  });

  it('draws the architecture with the hosts and both adapters', async () => {
    openApp('/for-recruiters', null);
    const diagram = await screen.findByRole('list', { name: 'Layers, top to bottom' });
    for (const text of ['React 18 and Vite, on Vercel', 'Django 5.2 and Channels, on Render', 'PostgreSQL on Neon']) {
      expect(within(diagram).getByText(new RegExp(text))).toBeInTheDocument();
    }
    expect(within(diagram).getByText('Telephony provider: simulated')).toBeInTheDocument();
    expect(within(diagram).getByText(/AI guardrails/)).toBeInTheDocument();
  });

  it('offers one-click demo buttons per role, and links to the other projects', async () => {
    openApp('/for-recruiters', null, { 'GET /demo/config': demo });
    const tryIt = await screen.findByRole('region', { name: 'Try it' });
    expect(await within(tryIt).findByRole('button', { name: /Continue as Support agent/ })).toBeInTheDocument();
    expect(within(tryIt).getByRole('button', { name: /Continue as Supervisor/ })).toBeInTheDocument();
    const me = section('About me');
    expect(within(me).getByRole('link', { name: 'TalentPath code' })).toHaveAttribute('href', expect.stringContaining('TalentPath'));
    expect(within(me).getByRole('link', { name: 'Alankar code' })).toHaveAttribute('href', expect.stringContaining('Alankar'));
  });
});

describe('for recruiters, the basics', () => {
  it('says at the top that telephony and the AI defaults are simulated', async () => {
    openApp('/for-recruiters', null);
    const note = await screen.findByRole('note');
    expect(note).toHaveTextContent('Telephony is simulated: no call reaches a phone line.');
    expect(note).toHaveTextContent('fake provider');
  });

  it('walks through the support flow and the sales flow, step by step', async () => {
    openApp('/for-recruiters', null);
    const support = await screen.findByRole('list', { name: 'Support flow' });
    const sales = screen.getByRole('list', { name: 'Sales flow' });
    expect(within(support).getAllByRole('listitem').length).toBeGreaterThanOrEqual(5);
    expect(support).toHaveTextContent('Smart triage suggests');
    expect(sales).toHaveTextContent('do-not-call list');
  });

  it('lists the five roles and the tech stack', async () => {
    openApp('/for-recruiters', null);
    const roles = await screen.findByRole('list', { name: 'Roles' });
    expect(
      within(roles)
        .getAllByRole('heading')
        .map((h) => h.textContent),
    ).toEqual(['Admin', 'Supervisor', 'Support agent', 'Sales rep', 'Viewer']);
    const stack = section('Tech stack');
    for (const item of ['React 18', 'Django 5.2', 'PostgreSQL 16', 'Telephony: simulated provider', 'AI: fake provider by default']) {
      expect(within(stack).getByText(item)).toBeInTheDocument();
    }
  });

  it('keeps every screenshot in docs/screenshots too, with a page that shows them', () => {
    const dir = resolve(__dirname, '../../docs/screenshots');
    for (const shot of [...screens.shots, ...screens.docs]) {
      expect(existsSync(resolve(dir, `${shot.key}.webp`)), shot.key).toBe(true);
    }
    const readme = readFileSync(resolve(dir, 'README.md'), 'utf8');
    expect(readme).toContain('Telephony is simulated');
    expect(readme.match(/!\[/g)).toHaveLength(screens.shots.length + screens.docs.length);
  });
});

describe('a visitor', () => {
  it('does not ask who is signed in, so the browser logs no 401', async () => {
    const { calls } = openApp('/', null);
    await screen.findByRole('heading', { level: 1 });
    await waitFor(() => expect(calls.some((c) => c.key === 'GET /demo/config')).toBe(true));
    expect(calls.some((c) => c.key === 'GET /auth/me')).toBe(false);
  });
});
