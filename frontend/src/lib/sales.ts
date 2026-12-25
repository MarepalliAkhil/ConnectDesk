import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import type { Tone } from '@/components/ui';
import { api } from './api';
import { refreshCalls, type Call } from './calls';
import type { Paginated, Ref } from './types';

export const STAGES: Record<string, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'info' },
  contacted: { label: 'Contacted', tone: 'neutral' },
  interested: { label: 'Interested', tone: 'accent' },
  follow_up: { label: 'Follow-up', tone: 'warning' },
  converted: { label: 'Converted', tone: 'success' },
  lost: { label: 'Lost', tone: 'neutral' },
};

export const OUTCOMES: Record<string, string> = {
  connected: 'Connected',
  interested: 'Interested',
  callback: 'Callback requested',
  converted: 'Converted',
  not_interested: 'Not interested',
  wrong_number: 'Wrong number',
  no_answer: 'No answer',
  busy: 'Busy',
  switched_off: 'Switched off',
};

export const LEAD_PRIORITIES: Record<number, { label: string; tone: Tone }> = {
  1: { label: 'High', tone: 'accent' },
  2: { label: 'Normal', tone: 'neutral' },
  3: { label: 'Low', tone: 'neutral' },
};

export interface Lead {
  id: string;
  name: string;
  phone: string;
  phone_masked: boolean;
  email: string;
  company: string;
  source: string;
  consent_source: string;
  consent_at: string | null;
  time_zone: string;
  owner: Ref | null;
  stage: string;
  stage_label: string;
  tags: string[];
  notes: string;
  score: number;
  score_reasons: { text: string; points: number }[];
  contact: string | null;
  created_at: string;
}

export interface FollowUp {
  id: string;
  lead: Ref & { phone: string };
  rep: Ref;
  campaign: string | null;
  due_at: string;
  overdue: boolean;
  priority: number;
  priority_label: string;
  note: string;
  status: 'open' | 'done' | 'cancelled';
}

export interface LeadDetail extends Lead {
  attempts: {
    id: string;
    rep: string | null;
    campaign: string | null;
    outcome: string;
    outcome_label: string;
    notes: string;
    talk_seconds: number;
    at: string;
  }[];
  follow_ups: FollowUp[];
  not_callable: string;
}

export interface Progress {
  total: number;
  waiting: number;
  done: number;
  skipped: number;
  converted: number;
}
export interface Campaign {
  id: string;
  name: string;
  script: string;
  window_start: string;
  window_end: string;
  active: boolean;
  order: 'added' | 'score';
  reps: Ref[];
  progress: Progress;
}
export interface CampaignList extends Paginated<Campaign> {
  people: Ref[];
  placeholders: string[];
}
export interface CampaignEntry {
  id: string;
  lead: Ref & { phone: string };
  rep: string | null;
  stage_label: string;
  status: 'waiting' | 'done' | 'skipped';
  attempts: number;
  skip_reason: string;
  next_try_at: string | null;
}

export interface Dialer {
  session: {
    state: 'running' | 'paused' | 'ended';
    campaign: Ref;
    skipped: { lead: string; name: string; reason: string }[];
    waiting: number;
    total: number;
    done: number;
  } | null;
  attempt: { id: string; lead: Lead; script: string; campaign: string | null; call: Call; ended: boolean; answered: boolean } | null;
  next_at: string | null;
}

export interface ImportReport {
  columns: string[];
  mapping: Record<string, number>;
  sample: string[][];
  total: number;
  ready: number;
  duplicates: { row: number; name: string; message: string }[];
  errors: { row: number; name: string; message: string }[];
  imported: number;
}

export interface Numbers {
  calls: number;
  connected: number;
  talk_seconds: number;
  conversions: number;
  due: number;
  on_time: number;
  connected_percent: number | null;
  conversion_percent: number | null;
  on_time_percent: number | null;
}
export interface Performance {
  period: 'day' | 'week';
  periods: (Numbers & { start: string })[];
  reps: (Numbers & Ref)[];
}
export interface SalesHome {
  rep: {
    follow_ups: FollowUp[];
    follow_ups_total: number;
    overdue: number;
    campaigns: { id: string; name: string; total: number; waiting: number; converted: number; percent: number | null }[];
    calls: number;
    conversion_percent: number | null;
  } | null;
  leaderboard: (Numbers & Ref)[] | null;
}
export interface Rule {
  outcome: string;
  label: string;
  stage: string;
  retry_minutes: number;
  max_attempts: number;
}

export const percentText = (value: number | null) => (value === null ? 'none yet' : `${value}%`);

export function refreshSales(client: QueryClient): void {
  refreshCalls(client);
  for (const key of ['leads', 'lead', 'campaigns', 'campaign', 'performance']) void client.invalidateQueries({ queryKey: [key] });
}

export const useCampaigns = (enabled = true) =>
  useQuery({ queryKey: ['campaigns'], queryFn: () => api<CampaignList>('/campaigns?page_size=100'), enabled });

/** Starting, pausing and calling the next lead, or one lead by hand. The answer is always the dialer's state. */
export function useDialerAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = 'POST', body }: { path: string; method?: 'POST' | 'PATCH'; body?: unknown }) =>
      api<Dialer>(path, { method, body }),
    onSuccess: (data) => {
      client.setQueryData(['dialer'], data);
      refreshSales(client);
    },
  });
}

/** "2026-12-24T15:30" for a datetime-local input, in the time of this browser. */
export function localInput(date: Date): string {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
