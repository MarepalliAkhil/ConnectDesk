import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import axe from 'axe-core';
import { MemoryRouter } from 'react-router-dom';
import { expect, vi } from 'vitest';
import { AppRoutes } from '@/App';
import { AuthProvider } from '@/auth/AuthContext';
import { setCurrentOrg } from '@/lib/api';
import { brand } from '@/lib/product';
import type { User } from '@/lib/types';
import { CALL_ANSWERS } from './calls';
import { DESK_ANSWERS } from './desk';
import { DESKAI_ANSWERS } from './deskai';

/** Helpers for whole-app tests: a fake API answered from a table, and an accessibility check. */
export const user = (role: string, extra: Partial<User> = {}): User => ({
  id: 'u1',
  email: 'asha@acme.test',
  full_name: 'Asha Rao',
  role,
  role_label: brand.roles.find((r) => r.key === role)!.label,
  org: { id: 'o1', name: 'Acme', is_demo: false },
  org_count: 1,
  is_platform_admin: false,
  dashboard: brand.home,
  ...extra,
});

const none = { count: 0, next: null, previous: null, results: [] };
const consent = { accepted: false, version: '1', accepted_at: null, notice: 'Uses an AI service.' };
const DEFAULTS: Record<string, unknown> = {
  ...DESK_ANSWERS,
  ...DESKAI_ANSWERS,
  ...CALL_ANSWERS,
  'GET /notifications': { ...none, unread_count: 0, held_count: 0 },
  'POST /realtime/ticket': { ticket: 't' },
  'GET /demo/config': { demo_login: false, accounts: [] },
  'GET /dashboard': {
    tiles: [{ key: 'n', label: 'Notes', value: 3, link: '/notes' }],
    charts: [{ key: 'c', title: 'Notes per week', x_label: 'Week', y_label: 'Notes', points: [{ x: '1 Jan', y: 2 }] }],
  },
  'GET /notes': none,
  'GET /members': none,
  'GET /invites': none,
  'GET /audit': none,
  'GET /outbox': { ...none, provider: 'console', counts: {} },
  'GET /ai/status': { available: false, consent },
  'GET /ai/settings': {
    ...{ enabled: false, agents: { workspace: true }, per_user_daily_requests: 1, org_daily_requests: 1, monthly_budget: '1' },
    ...{ timeout_seconds: 9, retries: 1, breaker_failures: 1, breaker_cooldown_seconds: 60, max_tool_calls: 1, max_output_tokens: 99 },
    ...{ memory_turns: 1, currency: 'INR', provider: 'fake', chat_model: '', provider_key: 'set', budget_shutoff_month: '' },
  },
  'GET /ai/usage': {
    ...{ days: 30, turns: 0, by_outcome: {}, input_tokens: 0, output_tokens: 0, month_spend: '0', breaker_open: false, recent: [] },
  },
};

export type Answer = unknown | ((body: unknown) => { status?: number; body?: unknown });
export interface Call {
  key: string;
  url: string;
  body: unknown;
  headers: Record<string, string>;
}

/** Opens the app at `path`. `me` is who is signed in; `answers` are keyed "METHOD /path" without the query. */
export function openApp(path: string, me: User | null, answers: Record<string, Answer> = {}) {
  const calls: Call[] = [];
  let current = me;
  document.cookie = `${brand.slug}_csrf=token`;
  // What the server sets with a session; signIn() in the tests answers like the server, so set it here too.
  document.cookie = me ? `${brand.slug}_session=1` : `${brand.slug}_session=; Max-Age=0`;
  setCurrentOrg('');
  const table: Record<string, Answer> = {
    ...DEFAULTS,
    'GET /auth/me': () => (current ? { body: { user: current } } : { status: 401, body: { detail: 'No.' } }),
    'POST /auth/refresh': () => ({ status: 401, body: {} }),
    'GET /profile': me && {
      ...me,
      job_title: '',
      phone: '',
      notification_categories: [{ key: 'team', label: 'Team', on: true }],
      quiet_hours: { quiet_enabled: true, quiet_start: '21:00', quiet_end: '08:00', digest_time: '08:30', time_zone: 'Asia/Kolkata' },
    },
    ...answers,
  };
  vi.stubGlobal('fetch', async (input: string, init: RequestInit = {}) => {
    const key = `${init.method ?? 'GET'} ${input.replace('/api', '').split('?')[0]}`;
    const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : init.body;
    calls.push({ key, url: input, body, headers: init.headers as Record<string, string> });
    if (!(key in table)) throw new Error(`No answer for ${key}`);
    const answer = table[key];
    const { status = 200, body: out = null } = typeof answer === 'function' ? answer(body) : { body: answer };
    const signedIn = (out as { user?: User } | null)?.user;
    if (signedIn) current = signedIn;
    if (typeof out === 'string') return new Response(out, { status, headers: { 'content-type': 'text/event-stream' } });
    return new Response(status === 204 ? null : JSON.stringify(out), { status, headers: { 'content-type': 'application/json' } });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrap = (children: ReactNode) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>{children}</AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  return { ...render(wrap(<AppRoutes />)), calls };
}

export async function expectAccessible() {
  // Colours are checked in product.test.ts: jsdom does not lay the page out.
  const { violations } = await axe.run(document.body, { rules: { 'color-contrast': { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' | ')}`)).toEqual([]);
}
