import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api } from './api';
import type { Priority, Ref } from './types';

/** Desk AI: what the server suggests. Every suggestion is only shown; a person decides what happens. */
export const GOLDEN_RULES = [
  'AI suggests, humans decide.',
  'AI never sends a message, changes a ticket, closes anything or dials anyone by itself: every action is a card you confirm.',
  'Emails, phone numbers and card-like numbers are removed before any text goes to an AI service.',
  'Suggestions never show internal notes or internal articles to customers.',
];

export type Mood = 'positive' | 'neutral' | 'frustrated' | 'angry';
export type Tone = 'friendly' | 'formal' | 'short';
export type Source = 'ai' | 'rules';

export interface Bullet {
  text: string;
  links: { label: string; to: string }[];
}

export interface Sentiment {
  label: Mood;
  phrases: { text: string; message?: string }[] | string[];
  trend?: Mood[];
  risk?: { level: 'low' | 'medium' | 'high'; reasons: string[] };
  source?: Source;
}

export interface Cite {
  id: string;
  title: string;
  slug: string;
  url: string;
}

export interface ReplyOption {
  text: string;
  cites: Cite[];
  tone: Tone;
  placeholders: string[];
}

export interface ArticleHit {
  id: string;
  title: string;
  slug: string;
  public: boolean;
  heading: string;
  excerpt: string;
  score: number;
  coverage: number;
}

export interface NextAction {
  kind: 'notify_supervisor' | 'set_team' | 'send_article' | 'offer_callback' | 'merge' | 'kb_draft';
  label: string;
  reason: string;
}

export interface Assist {
  notice: string;
  model: boolean;
  summary: { bullets: Bullet[]; source: Source };
  sentiment: Sentiment;
  replies: { options: ReplyOption[]; source: Source; articles: ArticleHit[]; mood: Mood; suggestion: string };
  actions: NextAction[];
}

export interface CallAssist {
  notice: string;
  label: string;
  running: string[];
  lines: number;
  sentiment: { label: Mood; phrases: string[] };
  wrap_up: { disposition: string; disposition_label: string; notes: string; reason: string; suggestion: string };
  customer: { bullets: Bullet[]; source: Source } | null;
  source: Source;
}

export interface DeskCard {
  id: string;
  tool: string;
  summary: string;
  status: 'pending' | 'done' | 'cancelled' | 'expired' | 'failed';
  expires_at: string;
  result: { summary?: string } | null;
}

export type TriageField = 'category' | 'priority' | 'team' | 'tags';

export interface Triage {
  conversation: string;
  subject: string;
  contact: string;
  channel: string;
  created_at: string;
  category: string;
  category_label: string;
  priority: Priority;
  team: Ref | null;
  tags: string[];
  confidence: Record<TriageField, number>;
  overall: number;
  preselect: Record<TriageField, boolean>;
  in_queue: boolean;
  reasons: string[];
  duplicate: { id: string; number: string; subject: string } | null;
  duplicate_reason: string;
  source: Source;
  status: 'pending' | 'confirmed' | 'dismissed';
  applied: string[];
  current: { category: string; priority: Priority; team: string; tags: string[] };
  categories: { key: string; label: string }[];
}

export interface TriageQueue {
  results: Triage[];
  queue_below: number;
  preselect_at: number;
  auto_apply: boolean;
}

export interface Article {
  id: string;
  title: string;
  slug: string;
  category: string;
  tags: string[];
  status: 'draft' | 'published';
  visibility: 'internal' | 'public';
  author: string | null;
  source_ticket: { id: string; number: string } | null;
  updated_at: string;
  published_at: string | null;
  excerpt: string;
  body?: string;
  match?: ArticleHit;
}

export interface HelpArticle {
  name?: string;
  title: string;
  slug: string;
  category: string;
  updated_at: string;
  excerpt: string;
  body?: string;
}

export interface ScoreItem {
  key: string;
  label: string;
  hint: string;
  weight: number;
}

export interface Review {
  id: string;
  kind: 'call' | 'conversation';
  target: string | null;
  title: string;
  agent: Ref;
  items: ScoreItem[];
  ai_scores: Record<string, { score: number; reason: string; evidence: string[] }>;
  scores: Record<string, number>;
  ai_total: number;
  total: number;
  feedback: string;
  status: 'draft' | 'final';
  source: Source;
  created_at: string;
  finalised_at: string | null;
  finalised_by: string | null;
  lines: { who: string; text: string }[];
  ticket?: { id: string; number: string } | null;
}

export interface QADashboard {
  agents: { id: string; name: string; reviews: number; average: number }[];
  items: { key: string; label: string; percent: number }[];
  coach: { key: string; label: string; percent: number }[];
  trend: { week: string; average: number | null; reviews: number }[];
  drafts: number;
  final: number;
}

export interface Candidate {
  kind: 'call' | 'conversation';
  id: string;
  title: string;
  agent: string;
  at: string;
}

export interface Objection {
  key: string;
  label: string;
  quote: string;
  response: string;
}

export interface Coaching {
  coaching: { objections: Objection[]; follow_up: string; source: Source; label: string } | null;
  lead: { score: number; reasons: ScoreReason[] };
}

export interface ScoreReason {
  text: string;
  points: number;
}

export interface PlaybookItem {
  key: string;
  label: string;
  keywords: string[];
  response: string;
}

export interface Insights {
  reasons: { key: string; label: string; count: number; previous: number }[];
  volume: { day: string; count: number }[];
  emerging: { phrase: string; today: number; average: number; times: number; text: string }[];
  deflection: { kind: 'article' | 'gap'; title: string; count: number; text: string; article?: string; category?: string }[];
  acceptance: { feature: string; shown: number; accepted: number; percent: number | null }[];
  cost: { day: string; calls: number; cost: string }[];
  currency: string;
  mood: Record<string, number>;
}

export interface DeskAiSettings {
  features: Record<string, boolean>;
  feature_labels: Record<string, string>;
  provider: string;
  providers: { value: string; label: string; ready: boolean }[];
  preselect_at: number;
  queue_below: number;
  auto_apply: boolean;
  auto_apply_at: number;
  daily_calls: number;
  categories: { key: string; label: string; team: string; keywords: string[] }[];
}

export interface SavedView {
  id: string;
  name: string;
  filters: Record<string, string>;
  pinned: boolean;
  team: Ref | null;
  owner: string;
  mine: boolean;
}

export const MOODS: Record<Mood, { label: string; tone: 'success' | 'neutral' | 'warning' | 'danger' }> = {
  positive: { label: 'Positive', tone: 'success' },
  neutral: { label: 'Neutral', tone: 'neutral' },
  frustrated: { label: 'Frustrated', tone: 'warning' },
  angry: { label: 'Angry', tone: 'danger' },
};

export const FEATURE_NAMES: Record<string, string> = {
  assist: 'Agent assist',
  triage: 'Triage',
  qa: 'Quality',
  coaching: 'Sales coaching',
  insights: 'Insights',
  kb: 'Article drafts',
};

/** The words of a phrase, whatever shape the server sent it in. */
export const phraseText = (p: Sentiment['phrases'][number]) => (typeof p === 'string' ? p : p.text);

/** The server answers 404 when a Desk AI feature is switched off: then the page shows nothing. */
export const useAssist = (conversation: string, tone: Tone, enabled: boolean) =>
  useQuery({
    queryKey: ['desk-ai', 'assist', conversation, tone],
    queryFn: () => api<Assist>(`/desk-ai/assist/conversations/${conversation}?tone=${tone}`),
    enabled,
    staleTime: 30_000,
    retry: false,
  });

export const useCallAssist = (call: string, enabled: boolean, live: boolean) =>
  useQuery({
    queryKey: ['desk-ai', 'call', call, live ? 'live' : 'after'],
    queryFn: () => api<CallAssist>(`/desk-ai/assist/calls/${call}`),
    enabled,
    retry: false,
    refetchInterval: live ? 10_000 : false,
  });

export const useTriage = (conversation: string, enabled: boolean) =>
  useQuery({
    queryKey: ['desk-ai', 'triage', conversation],
    queryFn: () => api<{ triage: Triage | null }>(`/triage/${conversation}`),
    enabled,
    retry: false,
  });

/** Tells the server what the person did with a suggestion; it counts towards the acceptance rate. */
export const sendFeedback = (suggestion: string, accepted: boolean) =>
  api('/desk-ai/feedback', { method: 'POST', body: { suggestion, accepted } }).catch(() => undefined);

export const refreshDeskAi = (client: QueryClient) => void client.invalidateQueries({ queryKey: ['desk-ai'] });

/*
 * "Insert" puts a suggested reply into the composer of that conversation, never sends it. The composer
 * listens; the assist panel speaks.
 */
type Listener = (text: string) => void;
const listeners = new Map<string, Set<Listener>>();

export function onInsert(conversation: string, listener: Listener): () => void {
  const set = listeners.get(conversation) ?? new Set();
  set.add(listener);
  listeners.set(conversation, set);
  return () => set.delete(listener);
}

export function insertReply(conversation: string, text: string): boolean {
  const set = listeners.get(conversation);
  set?.forEach((l) => l(text));
  return Boolean(set?.size);
}

/** Markdown of help articles, as safe blocks: no HTML from the text is ever rendered. */
export type MdBlock = { kind: 'h'; level: 2 | 3; text: string } | { kind: 'p'; text: string } | { kind: 'ul' | 'ol'; items: string[] };

export function parseMarkdown(text: string): MdBlock[] {
  const out: MdBlock[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) out.push({ kind: 'p', text: para.join(' ') });
    para = [];
  };
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd();
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    if (!line.trim()) {
      flush();
    } else if (heading) {
      flush();
      out.push({ kind: 'h', level: heading[1].length >= 3 ? 3 : 2, text: heading[2] });
    } else if (bullet || numbered) {
      flush();
      const kind = bullet ? 'ul' : 'ol';
      const item = (bullet ?? numbered)![1];
      const last = out.at(-1);
      if (last && last.kind === kind) last.items.push(item);
      else out.push({ kind, items: [item] });
    } else {
      para.push(line.trim());
    }
  }
  flush();
  return out;
}

/** **bold**, *italic* and `code` inside a line, as pieces; everything else stays plain text. */
export function inlinePieces(text: string): { kind: 'text' | 'b' | 'i' | 'code'; text: string }[] {
  const out: { kind: 'text' | 'b' | 'i' | 'code'; text: string }[] = [];
  const re = /\*\*([^*]+)\*\*|`([^`]+)`|\*([^*]+)\*|_([^_]+)_/g;
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (m.index! > at) out.push({ kind: 'text', text: text.slice(at, m.index) });
    if (m[1]) out.push({ kind: 'b', text: m[1] });
    else if (m[2]) out.push({ kind: 'code', text: m[2] });
    else out.push({ kind: 'i', text: m[3] ?? m[4] });
    at = m.index! + m[0].length;
  }
  if (at < text.length) out.push({ kind: 'text', text: text.slice(at) });
  return out;
}
