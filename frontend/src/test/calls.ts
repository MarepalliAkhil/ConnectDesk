import type { Call, CallDetail, Callback, CallSettings, Phone, PhoneHome, Tree, Wallboard } from '@/lib/calls';
import type { Campaign, CampaignEntry, CampaignList, Dialer, FollowUp, Lead, LeadDetail, Performance, SalesHome } from '@/lib/sales';
import { list } from './desk';

/** Example records of the call centre and of sales calling. */
const support = { id: 't1', name: 'Support' };
export const call: Call = {
  ...{ id: 'p1', direction: 'incoming', status: 'ringing', result: '', result_label: '', number: '+91 90000 11000', number_masked: false },
  ...{ name: 'Mina Das', contact: { id: 'c1', name: 'Mina Das' }, team: support, agent: { id: 'u1', name: 'Asha Rao' } },
  ...{ ivr_path: [{ digit: '2', label: 'Help' }], created_at: '2026-01-02T10:00:00Z', talk_seconds: null, wait_seconds: 4 },
  ...{ muted: false, on_hold: false, consult: null, transfers: [], disposition: '', disposition_label: '', notes: '', wrapped_up: false },
  ...{ conversation: null, attempt: null },
};
export const callDetail = (changes: Partial<CallDetail> = {}): CallDetail => ({
  ...call,
  card: { id: 'c1', name: 'Mina Das', company: 'Das Traders', language: 'Hindi', tags: ['vip'], notes: 'Prefers a call' },
  sample_transcript: [],
  ...changes,
});
export const phone = (changes: Partial<Phone> = {}): Phone => ({
  ...{ state: 'available', seconds: 60, wrap_up_left: null, call: null, consulted: false, to_wrap_up: null },
  dispositions: [
    { key: 'resolved', label: 'Resolved' },
    { key: 'wrong_number', label: 'Wrong number' },
  ],
  ...changes,
});
export const callback: Callback = {
  ...{ id: 'b1', number: '+91 90000 11000', contact: { id: 'c1', name: 'Mina Das' }, team: support, reason: 'missed' },
  ...{ reason_label: 'Nobody answered', note: '', times: 2, status: 'open', assignee: null, created_at: '2026-01-02T10:00:00Z' },
  ...{ due_at: '2026-01-02T11:00:00Z', timer: { state: 'breached', left: -120, running: false } },
};
export const wallboard: Wallboard = {
  ...{ waiting: 1, longest_wait: 30, open: true, calls_today: 12, callbacks_open: 3, callbacks_late: 1 },
  service_level: { seconds: 20, percent: 80, answered: 8, abandoned: 2, abandoned_percent: 20 },
  teams: [{ ...support, priority: 1, waiting: 1, total: 12, answered: 8, lost: 2 }],
  states: { available: 1, on_call: 0, wrap_up: 0, break: 0, offline: 1 },
  agents: [
    { id: 'u1', name: 'Asha Rao', teams: ['Support'], state: 'available', ringing: false, seconds: 60 },
    { id: 'u2', name: 'Ravi Shah', teams: [], state: 'offline', ringing: false, seconds: null },
  ],
};
export const tree: Tree = {
  start: 'main',
  menus: {
    main: {
      prompt: 'Press 1 for Sales, 2 for Help.',
      options: [
        { digit: '1', label: 'Sales', action: 'queue', team: 't1' },
        { digit: '2', label: 'Help', action: 'menu', menu: 'help' },
      ],
    },
    help: { prompt: 'Press 1.', options: [{ digit: '1', label: 'Lamps', action: 'queue', team: 't1' }] },
  },
};
const settings: CallSettings = {
  ...{
    wrap_up_seconds: 30,
    ring_seconds: 20,
    service_level_seconds: 20,
    callback_minutes: 60,
    after_hours: 'voicemail',
    auto_calls: false,
  },
  queues: [{ team: 't1', name: 'Support', priority: 1, max_wait_seconds: 120, overflow_team: null, callback_after_seconds: 60 }],
};
const phoneHome: PhoneHome = { me: { state: 'available', handled: 4 }, callbacks: { open: 3, late: 1 }, wallboard };

export const lead: Lead = {
  ...{ id: 'l1', name: 'Tara Jain', phone: '•••••• 0001', phone_masked: true, email: '', company: 'Jain Cafe', source: 'Trade fair' },
  ...{ consent_source: 'Signed at the stand', consent_at: '2026-01-01', time_zone: 'Asia/Kolkata', owner: { id: 'u1', name: 'Asha Rao' } },
  ...{ stage: 'new', stage_label: 'New', tags: ['warm'], notes: '', contact: null, created_at: '2026-01-01T10:00:00Z' },
  score: 45,
  score_reasons: [
    { text: 'Stage: new', points: 20 },
    { text: 'Asked for pricing twice', points: 25 },
  ],
};
export const followUp: FollowUp = {
  ...{ id: 'f1', lead: { id: 'l1', name: 'Tara Jain', phone: '•••••• 0001' }, rep: { id: 'u1', name: 'Asha Rao' }, campaign: null },
  ...{ due_at: '2026-01-02T10:00:00Z', overdue: true, priority: 1, priority_label: 'High', note: 'Wants prices', status: 'open' },
};
export const leadDetail: LeadDetail = {
  ...lead,
  attempts: [
    {
      ...{ id: 'a0', rep: 'Asha Rao', campaign: 'Spring', outcome: 'busy', outcome_label: 'Busy', notes: '', talk_seconds: 0 },
      at: '2026-01-02T10:00:00Z',
    },
  ],
  follow_ups: [followUp],
  not_callable: '',
};
export const campaign: Campaign = {
  ...{ id: 'g1', name: 'Spring', script: 'Hello {lead.first_name}', window_start: '09:00', window_end: '21:00', active: true },
  order: 'added',
  ...{ reps: [{ id: 'u1', name: 'Asha Rao' }], progress: { total: 10, waiting: 6, done: 3, skipped: 1, converted: 1 } },
};
const campaigns: CampaignList = {
  ...list(campaign),
  people: [{ id: 'u1', name: 'Asha Rao' }],
  placeholders: ['lead.first_name'],
};
const entry: CampaignEntry = {
  ...{ id: 'e1', lead: followUp.lead, rep: 'Asha Rao', stage_label: 'New', status: 'skipped', attempts: 0 },
  ...{ skip_reason: 'On the do-not-call list', next_try_at: null },
};
export const dialer = (changes: Partial<Dialer> = {}): Dialer => ({ session: null, attempt: null, next_at: null, ...changes });
const numbers = {
  ...{ calls: 10, connected: 6, talk_seconds: 600, conversions: 2, due: 4, on_time: 3 },
  ...{ connected_percent: 60, conversion_percent: 33, on_time_percent: 75 },
};
const performance: Performance = {
  period: 'day',
  periods: [{ start: '2026-01-02', ...numbers }],
  reps: [{ id: 'u1', name: 'Asha Rao', ...numbers }],
};
export const salesHome: SalesHome = {
  rep: {
    ...{ follow_ups: [followUp], follow_ups_total: 1, overdue: 1, calls: 10, conversion_percent: 33 },
    campaigns: [{ id: 'g1', name: 'Spring', total: 10, waiting: 6, converted: 1, percent: 40 }],
  },
  leaderboard: null,
};

export const CALL_ANSWERS: Record<string, unknown> = {
  'GET /phone/me': phone(),
  'GET /phone/home': phoneHome,
  'GET /phone/calls': list({ ...call, status: 'ended', result: 'answered', result_label: 'Answered', talk_seconds: 75 }),
  'GET /phone/calls/p1': callDetail({ status: 'ended', result: 'answered', result_label: 'Answered', talk_seconds: 75 }),
  'GET /phone/callbacks': list(callback),
  'GET /phone/wallboard': wallboard,
  'GET /phone/simulate': { calls: [], menu: tree, open: true },
  'GET /phone/settings': settings,
  'GET /phone/ivr': { tree, problems: [] },
  'GET /dnc': list({ id: 'd1', number: '+91 80000 10001', reason: 'Asked us', added_by: 'Asha Rao', created_at: '2026-01-02T10:00:00Z' }),
  'GET /leads': list(lead),
  'GET /leads/:id': leadDetail,
  'GET /leads/l1': leadDetail,
  'GET /campaigns': campaigns,
  'GET /campaigns/:id': { ...list(entry), campaign },
  'GET /campaigns/g1': { ...list(entry), campaign },
  'GET /dialer': dialer(),
  'GET /follow-ups': list(followUp),
  'GET /sales/rules': {
    results: [
      { outcome: 'connected', label: 'Connected', stage: 'contacted', retry_minutes: 0, max_attempts: 1 },
      { outcome: 'busy', label: 'Busy', stage: '', retry_minutes: 60, max_attempts: 3 },
    ],
  },
  'GET /sales/performance': performance,
  'GET /sales/home': { rep: null, leaderboard: performance.reps },
};
