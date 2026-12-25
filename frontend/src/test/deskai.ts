import type { Article, Assist, CallAssist, Coaching, DeskAiSettings, Insights, QADashboard, Review, Triage } from '@/lib/deskai';
import { list } from './desk';

/** Example answers of Desk AI for the tests. The conversation is v1 and its ticket k1, as in test/desk.ts. */
const cite = {
  id: 'a1',
  title: 'Resetting your router',
  slug: 'resetting-your-router',
  url: 'http://localhost/help/resetting-your-router',
};

export const assist: Assist = {
  notice: 'AI suggests, humans decide. Nothing is sent or changed until you choose it.',
  model: false,
  summary: {
    bullets: [
      { text: 'Mina Das, Das Traders: a customer since January 2026.', links: [{ label: 'Mina Das', to: '/contacts/c1' }] },
      { text: 'Open: CD-000002 “Lamp again”.', links: [{ label: 'CD-000002', to: '/tickets/k2' }] },
      { text: 'Mood now: frustrated; worse than before.', links: [] },
    ],
    source: 'rules',
  },
  sentiment: {
    label: 'frustrated',
    phrases: [{ text: 'Third time I write about this.', message: 'm1' }],
    trend: ['neutral', 'frustrated'],
    risk: { level: 'high', reasons: ['Third message without an answer.'] },
    source: 'rules',
  },
  replies: {
    options: [
      { text: 'Hi Mina,\n\nHere is what usually fixes it:\n1. Switch the router off.', cites: [cite], tone: 'friendly', placeholders: [] },
      {
        text: 'Hi Mina, could you tell me the time of the visit? [confirm the visit time]',
        cites: [],
        tone: 'friendly',
        placeholders: ['[confirm the visit time]'],
      },
    ],
    source: 'rules',
    articles: [
      {
        ...{ id: 'a1', title: 'Resetting your router', slug: 'resetting-your-router', public: true, heading: 'Steps' },
        ...{ excerpt: 'Switch the router **off** at the wall.', score: 0.8, coverage: 0.8 },
      },
    ],
    mood: 'frustrated',
    suggestion: 's1',
  },
  actions: [
    { kind: 'notify_supervisor', label: 'Tell a supervisor', reason: 'Risk of escalation: third message.' },
    { kind: 'send_article', label: 'Send article: Resetting your router', reason: 'It covers 80% of the words.' },
  ],
};

export const triage: Triage = {
  ...{ conversation: 'v1', subject: 'Broken lamp', contact: 'Mina Das', channel: 'email', created_at: '2026-01-02T10:00:00Z' },
  ...{
    category: 'damaged',
    category_label: 'Damaged item',
    priority: 'high',
    team: { id: 't1', name: 'Support' },
    tags: ['lamp', 'broken'],
  },
  confidence: { category: 82, priority: 55, team: 82, tags: 82 },
  overall: 45,
  preselect: { category: true, priority: false, team: true, tags: true },
  in_queue: true,
  reasons: ['Damaged item: mentions “broken”.'],
  duplicate: { id: 'k2', number: 'CD-000002', subject: 'Lamp again' },
  duplicate_reason: 'Same customer, open, shares the words “lamp”.',
  source: 'rules',
  status: 'pending',
  applied: [],
  current: { category: '', priority: 'high', team: 't1', tags: ['lamp'] },
  categories: [{ key: 'damaged', label: 'Damaged item' }],
};

export const callAssist: CallAssist = {
  notice: 'AI suggests, humans decide.',
  label: 'Built from the sample transcript: nobody spoke in this simulated call.',
  running: ['The caller says: My bill is wrong.', 'You said: I will correct it.'],
  lines: 2,
  sentiment: { label: 'angry', phrases: ['This is ridiculous.'] },
  wrap_up: {
    disposition: 'resolved',
    disposition_label: 'Resolved',
    notes: 'Caller: bill wrong. Result: resolved.',
    reason: 'The call mentions “fixed”.',
    suggestion: 's2',
  },
  customer: { bullets: [{ text: 'Mina Das: a customer since January 2026.', links: [] }], source: 'rules' },
  source: 'rules',
};

export const article: Article = {
  ...{ id: 'a1', title: 'Resetting your router', slug: 'resetting-your-router', category: 'connection', tags: [], status: 'published' },
  ...{
    visibility: 'public',
    author: 'Asha Rao',
    source_ticket: null,
    updated_at: '2026-01-02T10:00:00Z',
    published_at: '2026-01-02T10:00:00Z',
  },
  excerpt: 'Switch it off and on.',
  body: '## Steps\n\n1. Switch the router **off** at the wall.\n2. Wait one minute.\n\n<script>alert(1)</script>',
};

export const review: Review = {
  ...{ id: 'r1', kind: 'call', target: 'p1', title: 'Call with Mina Das', agent: { id: 'u1', name: 'Asha Rao' } },
  items: [
    { key: 'greeting', label: 'Greeting', hint: 'Says hello.', weight: 50 },
    { key: 'empathy', label: 'Empathy', hint: 'Acknowledges the problem.', weight: 50 },
  ],
  ai_scores: {
    greeting: { score: 2, reason: 'Found “hello”.', evidence: ['Hello, my name is Asha.'] },
    empathy: { score: 0, reason: 'No line of the agent shows empathy.', evidence: [] },
  },
  scores: { greeting: 2, empathy: 0 },
  ...{ ai_total: 50, total: 50, feedback: '', status: 'draft', source: 'rules', created_at: '2026-01-02T10:00:00Z' },
  ...{ finalised_at: null, finalised_by: null },
  lines: [
    { who: 'agent', text: 'Hello, my name is Asha.' },
    { who: 'caller', text: 'My bill is wrong.' },
  ],
};

const dashboard: QADashboard = {
  agents: [{ id: 'u1', name: 'Asha Rao', reviews: 3, average: 72 }],
  items: [
    { key: 'greeting', label: 'Greeting', percent: 90 },
    { key: 'empathy', label: 'Empathy', percent: 30 },
  ],
  coach: [{ key: 'empathy', label: 'Empathy', percent: 30 }],
  trend: [{ week: '2026-01-05', average: 72, reviews: 3 }],
  drafts: 1,
  final: 3,
};

export const insights: Insights = {
  reasons: [
    { key: 'connection', label: 'Connection or outage', count: 19, previous: 4 },
    { key: 'billing', label: 'Billing and payments', count: 8, previous: 9 },
  ],
  volume: [
    { day: '2026-01-01', count: 5 },
    { day: '2026-01-02', count: 12 },
  ],
  emerging: [{ phrase: 'router not connecting', today: 7, average: 0.5, times: 7, text: 'Spike: “router not connecting” up 7x today' }],
  deflection: [
    {
      kind: 'article',
      article: 'a1',
      title: 'Resetting your router',
      count: 10,
      text: '10 conversations asked what “Resetting your router” answers',
    },
    {
      kind: 'gap',
      category: 'speed',
      title: 'Slow speed',
      count: 8,
      text: '8 conversations about slow speed had no article that answers them',
    },
  ],
  acceptance: [{ feature: 'assist', shown: 37, accepted: 21, percent: 57 }],
  cost: [{ day: '2026-01-02', calls: 40, cost: '1.20' }],
  currency: 'INR',
  mood: { neutral: 4, angry: 1 },
};

const coaching: Coaching = {
  coaching: {
    objections: [{ key: 'price', label: 'Price', quote: 'It is too expensive', response: 'Ask what they compare it with.' }],
    follow_up: 'Hi Tara,\n\nThank you for your time. I will call again on [confirm the date and time].',
    source: 'rules',
    label: 'From the sample transcript and the notes. Check before you send anything.',
  },
  lead: { score: 45, reasons: [{ text: 'Asked for pricing twice', points: 25 }] },
};

export const deskAiSettings: DeskAiSettings = {
  features: { assist: true, triage: true, qa: true, coaching: true, insights: true, kb: true },
  feature_labels: {
    assist: 'Agent assist',
    triage: 'Smart triage',
    qa: 'Quality pre-scores',
    coaching: 'Sales coaching',
    insights: 'Insights',
    kb: 'Article drafts',
  },
  provider: 'env',
  providers: [
    { value: 'rules', label: 'No AI: rules only', ready: true },
    { value: 'env', label: "Server's AI provider: fake", ready: true },
  ],
  ...{ preselect_at: 70, queue_below: 50, auto_apply: false, auto_apply_at: 85, daily_calls: 2000 },
  categories: [{ key: 'damaged', label: 'Damaged item', team: 'Support', keywords: ['broken', 'damaged'] }],
};

export const playbook = {
  items: [{ key: 'price', label: 'Price', keywords: ['expensive'], response: 'Ask what they compare it with.' }],
};

/** What the fake API of test/app.tsx answers for Desk AI unless a test says otherwise. */
export const DESKAI_ANSWERS: Record<string, unknown> = {
  'GET /desk-ai/assist/conversations/v1': assist,
  'GET /desk-ai/assist/calls/p1': callAssist,
  'GET /triage': { results: [triage], queue_below: 50, preselect_at: 70, auto_apply: false },
  'GET /triage/v1': { triage },
  'GET /kb': { results: [article] },
  'GET /kb/:id': article,
  'GET /kb/a1': article,
  'GET /public/help': { name: 'Bluekite Broadband', results: [article] },
  'GET /public/help/resetting-your-router': { name: 'Bluekite Broadband', ...article },
  'GET /qa/reviews': list(review),
  'GET /qa/reviews/:id': review,
  'GET /qa/reviews/r1': review,
  'GET /qa/candidates': {
    results: [{ kind: 'call', id: 'p1', title: 'Call with Mina Das', agent: 'Asha Rao', at: '2026-01-02T10:00:00Z' }],
  },
  'GET /qa/dashboard': dashboard,
  'GET /qa/scorecard': { items: review.items },
  'GET /insights': insights,
  'GET /desk-ai/settings': deskAiSettings,
  'GET /sales/playbook': playbook,
  'GET /sales/attempts/a0/coaching': coaching,
  'GET /inbox/views': { results: [] },
  'POST /desk-ai/feedback': { id: 's1', status: 'accepted' },
};
