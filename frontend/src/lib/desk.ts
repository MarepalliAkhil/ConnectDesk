import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import type { Tone } from '@/components/ui';
import { api } from './api';
import type { AnyIcon } from '@/components/Icon';
import type { Canned, Channel, Paginated, Company, Priority, Teams } from './types';

/** The fixed lists of the desk, in the words the pages use. The server checks every value again. */
export const CHANNELS: Record<Channel, { label: string; icon: AnyIcon }> = {
  email: { label: 'Email', icon: 'mail' },
  chat: { label: 'Web chat', icon: 'chat' },
  phone: { label: 'Phone', icon: 'phone' },
  form: { label: 'Form', icon: 'clipboard' },
};

export const PRIORITIES: Record<Priority, { label: string; tone: Tone }> = {
  urgent: { label: 'Urgent', tone: 'danger' },
  high: { label: 'High', tone: 'accent' },
  normal: { label: 'Normal', tone: 'neutral' },
  low: { label: 'Low', tone: 'neutral' },
};

export const CONVERSATION_STATUS = { open: 'Open', pending: 'Pending customer', closed: 'Closed' };

export const TICKET_STATUS: Record<string, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'info' },
  open: { label: 'Open', tone: 'info' },
  pending: { label: 'Pending customer', tone: 'warning' },
  on_hold: { label: 'On hold', tone: 'neutral' },
  resolved: { label: 'Resolved', tone: 'success' },
  closed: { label: 'Closed', tone: 'neutral' },
};

export const TICKET_TYPES: Record<string, string> = {
  question: 'Question',
  problem: 'Problem',
  request: 'Request',
  complaint: 'Complaint',
  sales: 'Sales enquiry',
};

export const CALL_OUTCOMES: Record<string, string> = {
  answered: 'Answered',
  no_answer: 'No answer',
  busy: 'Busy',
  voicemail: 'Left a voicemail',
  callback: 'Call back later',
};

export const useTeams = () => useQuery({ queryKey: ['teams'], queryFn: () => api<Teams>('/teams'), staleTime: 60_000 });

export const useCanned = (enabled = true) =>
  useQuery({
    queryKey: ['canned'],
    queryFn: () => api<{ results: Canned[]; placeholders: string[] }>('/canned'),
    staleTime: 60_000,
    enabled,
  });

export const useCompanies = () =>
  useQuery({ queryKey: ['companies', 'all'], queryFn: () => api<Paginated<Company>>('/companies?page_size=200'), staleTime: 60_000 });

/** Who may be assigned a ticket of this team: its members, and those who work in every team. */
export function assignableIn(teams: Teams | undefined, teamId: string) {
  if (!teams) return [];
  const members = new Set(teams.results.find((t) => t.id === teamId)?.members.map((m) => m.id));
  return teams.people.filter((p) => p.any_team || members.has(p.id));
}

/** Filters live in the address, so a filtered list can be bookmarked and the back button works. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const set = (changes: Record<string, string>) =>
    setParams(
      (before) => {
        const next = new URLSearchParams(before);
        for (const [key, value] of Object.entries({ page: '', ...changes })) {
          if (value) next.set(key, value);
          else next.delete(key);
        }
        return next;
      },
      { replace: true },
    );
  return { get: (key: string) => params.get(key) ?? '', set, search: params.toString(), page: Number(params.get('page')) || 1 };
}

/** "Lamp, VIP" to ["Lamp", "VIP"]; the server tidies them further. */
export const splitTags = (text: string) =>
  text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean);
