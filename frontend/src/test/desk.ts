import type {
  Contact,
  ContactDetail,
  Conversation,
  ConversationDetail,
  DeskSettings,
  Home,
  Sla,
  Teams,
  Ticket,
  TicketDetail,
} from '@/lib/types';

/** Example records for the tests of the desk. */
export const list = <T>(...results: T[]) => ({ count: results.length, next: null, previous: null, results });

export const sla = (changes: Partial<Sla> = {}): Sla => ({
  state: 'ok',
  paused: false,
  running: true,
  next: 'first_response',
  first_response: { state: 'ok', left: 7200, target: 14400, due_at: null },
  resolution: { state: 'ok', left: 80000, target: 86400, due_at: null },
  ...changes,
});

const support = { id: 't1', name: 'Support' };
export const contact: Contact = {
  ...{ id: 'c1', name: 'Mina Das', email: 'mina@mailbox.in', phone: '+91 90000 11000', company: { id: 'co1', name: 'Das Traders' } },
  ...{ tags: ['vip'], language: 'Hindi', notes: 'Prefers a call', owner: null, created_at: '2026-01-01T10:00:00Z' },
};
export const contactDetail: ContactDetail = {
  ...contact,
  timeline: [
    { kind: 'ticket', id: 'k1', title: 'CD-000001: Broken lamp', text: 'Open', at: '2026-01-02T10:00:00Z', link: '/tickets/k1' },
    { kind: 'note', id: 'n1', title: 'Note by Asha Rao', text: 'Called twice', at: '2026-01-01T10:00:00Z', link: '' },
  ],
  duplicates: [{ ...contact, id: 'c2', name: 'M. Das' }],
};
export const conversation: Conversation = {
  ...{ id: 'v1', channel: 'email', subject: 'Broken lamp', status: 'open', priority: 'high', team: support, assignee: null },
  ...{ contact: { id: 'c1', name: 'Mina Das' }, tags: ['lamp'], unread: true, preview: 'It broke.', merged_into: null },
  last_message_at: '2026-01-02T10:00:00Z',
  ticket: { id: 'k1', number: 'CD-000001', status: 'open', sla: sla() },
};
export const conversationDetail: ConversationDetail = {
  ...conversation,
  unread: false,
  contact,
  messages: [
    { id: 'm1', kind: 'incoming', author: null, body: 'It broke.', created_at: '2026-01-02T10:00:00Z' },
    { id: 'm2', kind: 'note', author: 'Asha Rao', body: 'Ask the workshop', created_at: '2026-01-02T10:05:00Z' },
  ],
  calls: [],
};
export const ticket: Ticket = {
  ...{ id: 'k1', number: 'CD-000001', subject: 'Broken lamp', status: 'open', status_label: 'Open', priority: 'high', type: 'problem' },
  ...{ team: support, assignee: null, contact: { id: 'c1', name: 'Mina Das' }, channel: 'email', merged_into: null },
  created_at: '2026-01-02T10:00:00Z',
  sla: sla(),
};
export const ticketDetail: TicketDetail = {
  ...ticket,
  conversation: conversationDetail,
  survey: { rating: 4, comment: 'Good' },
  other_tickets: [{ id: 'k2', number: 'CD-000002', subject: 'Lamp again', status_label: 'New' }],
};
const teams: Teams = {
  results: [{ ...support, auto_assign: true, members: [{ id: 'u1', name: 'Asha Rao', away: false }] }],
  mine: ['t1'],
  people: [
    { id: 'u1', name: 'Asha Rao', any_team: false },
    { id: 'u9', name: 'Other Team', any_team: false },
  ],
};
const target = (first_response_minutes: number, resolution_minutes: number) => ({ first_response_minutes, resolution_minutes });
const settings: DeskSettings = {
  ...{ public_key: 'abc', time_zone: 'Asia/Kolkata', hours: { '0': ['09:00', '18:00'] }, greeting: 'Hello!', default_team: 't1' },
  holidays: [{ date: '2026-01-26', name: 'Republic Day' }],
  targets: { urgent: target(30, 240), high: target(60, 480), normal: target(240, 1440), low: target(480, 2700) },
};
const home: Home = {
  tiles: [{ key: 'mine', label: 'My open tickets', value: 1, link: '/tickets?view=mine' }],
  charts: [],
  lists: [
    {
      ...{ key: 'mine', title: 'My open tickets', empty: 'Nothing is assigned to you.' },
      items: [{ id: 'k1', title: 'CD-000001 Broken lamp', text: 'Mina Das', link: '/tickets/k1', priority: 'high', sla: sla() }],
    },
  ],
  no_team: false,
};

/** What the fake API of test/app.tsx answers unless a test says otherwise. ":id" is the page opened by the
 * test that visits every page. */
export const DESK_ANSWERS: Record<string, unknown> = {
  'GET /desk/availability': { away: false },
  'GET /desk/home': home,
  'GET /desk/settings': settings,
  'GET /teams': teams,
  'GET /canned': { results: [{ id: 'r1', title: 'Greeting', body: 'Hello {contact.first_name}' }], placeholders: ['contact.first_name'] },
  'GET /inbox': { ...list(conversation), views: { mine: 1, unassigned: 2, breaching: 3 } },
  'GET /inbox/:id': conversationDetail,
  'GET /inbox/v1': conversationDetail,
  'GET /tickets': list(ticket),
  'GET /tickets/:id': ticketDetail,
  'GET /tickets/k1': ticketDetail,
  'GET /contacts': list(contact),
  'GET /contacts/duplicates': { results: [{ same: ['email'], contacts: [contact, { ...contact, id: 'c2', name: 'M. Das' }] }] },
  'GET /contacts/:id': contactDetail,
  'GET /contacts/c1': contactDetail,
  'GET /companies': list({ id: 'co1', name: 'Das Traders', domain: 'das.example', plan: 'Gold', size: 12, contacts: 1 }),
  'GET /public/desk': { name: 'Bluekite Broadband', greeting: 'Hello! How can we help?', teams: [support] },
  'GET /public/survey': { status: 'ok', business: 'Bluekite Broadband', ticket: 'CD-000001' },
};
