import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { Tone } from '@/components/ui';
import { api } from './api';
import { refreshCalls, refreshDesk } from './live';
import type { Ref, TargetState } from './types';

export { refreshCalls };

/** The call centre, as the API describes it. Every call is simulated. */
export type State = 'available' | 'on_call' | 'wrap_up' | 'break' | 'offline';
export type CallStatus = 'ivr' | 'queued' | 'ringing' | 'dialing' | 'active' | 'ended';

export const STATES: Record<State, { label: string; tone: Tone; dot: string }> = {
  available: { label: 'Available', tone: 'success', dot: 'bg-success' },
  on_call: { label: 'On a call', tone: 'info', dot: 'bg-primary' },
  wrap_up: { label: 'Wrap-up', tone: 'warning', dot: 'bg-highlight' },
  break: { label: 'On a break', tone: 'accent', dot: 'bg-accent' },
  offline: { label: 'Offline', tone: 'neutral', dot: 'border-2 border-muted' },
};
export const CHOSEN: State[] = ['available', 'break', 'offline'];

export const CALL_STATUS: Record<CallStatus, string> = {
  ivr: 'In the menu',
  queued: 'Waiting',
  ringing: 'Ringing',
  dialing: 'Dialling',
  active: 'Talking',
  ended: 'Ended',
};

export const RESULTS: Record<string, string> = {
  answered: 'Answered',
  abandoned: 'Caller hung up',
  missed: 'Nobody answered',
  voicemail: 'Voicemail',
  callback: 'Asked for a callback',
  message: 'Heard a message',
  no_answer: 'No answer',
  busy: 'Busy',
  switched_off: 'Switched off',
  cancelled: 'Cancelled',
};

export interface Call {
  id: string;
  direction: 'incoming' | 'outgoing';
  status: CallStatus;
  result: string;
  result_label: string;
  number: string;
  number_masked: boolean;
  name: string;
  contact: Ref | null;
  team: Ref | null;
  agent: Ref | null;
  ivr_path: { digit: string; label: string }[];
  created_at: string;
  talk_seconds: number | null;
  wait_seconds: number | null;
  muted: boolean;
  on_hold: boolean;
  consult: (Ref & { joined: boolean }) | null;
  transfers: { kind: string; from: string; to: string; done: boolean }[];
  disposition: string;
  disposition_label: string;
  notes: string;
  wrapped_up: boolean;
  conversation: string | null;
  attempt: string | null;
}

export interface CallDetail extends Call {
  card: { id: string; name: string; company: string; language: string; tags: string[]; notes: string } | null;
  sample_transcript: { who: string; text: string; at: number }[];
}

export interface Phone {
  state: State;
  seconds: number | null;
  wrap_up_left: number | null;
  call: CallDetail | null;
  consulted: boolean;
  to_wrap_up: CallDetail | null;
  dispositions: { key: string; label: string }[];
}

export interface Callback {
  id: string;
  number: string;
  contact: Ref | null;
  team: Ref;
  reason: string;
  reason_label: string;
  note: string;
  times: number;
  status: 'open' | 'done' | 'cancelled';
  assignee: Ref | null;
  created_at: string;
  due_at: string;
  timer: { state: TargetState; left: number; running: boolean };
}

export interface WallboardSummary {
  waiting: number;
  longest_wait: number;
  open: boolean;
  service_level: {
    seconds: number;
    percent: number | null;
    answered: number;
    abandoned: number;
    abandoned_percent: number | null;
  };
  calls_today: number;
  callbacks_open: number;
  callbacks_late: number;
}

export interface Wallboard extends WallboardSummary {
  teams: { id: string; name: string; priority: number; waiting: number; total: number; answered: number; lost: number }[];
  states: Record<State, number>;
  agents: { id: string; name: string; teams: string[]; state: State; ringing: boolean; seconds: number | null }[];
}

export interface PhoneHome {
  me: { state: State; handled: number } | null;
  callbacks: { open: number; late: number };
  wallboard: WallboardSummary | null;
}

export interface MenuOption {
  digit: string;
  label: string;
  action: '' | 'queue' | 'message' | 'voicemail' | 'menu';
  team?: string;
  text?: string;
  menu?: string;
}
export interface Tree {
  start: string;
  menus: Record<string, { prompt: string; options: MenuOption[] }>;
}
export interface TreeProblem {
  menu: string;
  digit: string;
  message: string;
}

export interface QueueSettings {
  team: string;
  name: string;
  priority: number;
  max_wait_seconds: number;
  overflow_team: string | null;
  callback_after_seconds: number;
}
export interface CallSettings {
  wrap_up_seconds: number;
  ring_seconds: number;
  service_level_seconds: number;
  callback_minutes: number;
  after_hours: 'voicemail' | 'callback';
  auto_calls: boolean;
  queues: QueueSettings[];
}

/** How often to ask when no live event arrives. Asking is also what moves simulated time forward, so it is
 * quick while something happens. */
export function pollEvery(phone: Phone | undefined): number {
  if (phone?.call) return phone.call.status === 'active' ? 5_000 : 2_000;
  if (phone?.state === 'wrap_up') return 3_000;
  return phone?.state === 'available' ? 5_000 : 30_000;
}

export const usePhone = (enabled = true) =>
  useQuery({
    queryKey: ['phone'],
    queryFn: () => api<Phone>('/phone/me'),
    refetchInterval: (query) => pollEvery(query.state.data),
    enabled,
  });

/** One thing done with my phone. The answer is always the new state of the phone. */
export function usePhoneAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = 'POST', body }: { path: string; method?: 'POST' | 'PUT'; body?: unknown }) =>
      api<Phone>(`/phone${path}`, { method, body }),
    onSuccess: (phone, { path }) => {
      client.setQueryData(['phone'], phone);
      refreshCalls(client);
      if (path === '/state') {
        void client.invalidateQueries({ queryKey: ['teams'] });
        refreshDesk(client);
      }
    },
  });
}

/** `seconds` counted on since `at` (dataUpdatedAt), every second. */
export function useCounting(seconds: number, at: number, step: 1 | -1 = 1): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(timer);
  }, [at]);
  return Math.max(0, seconds + step * Math.max(0, Math.floor((now - at) / 1000)));
}

/** 75 to "1:15", 3700 to "1:01:40". */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const [hours, minutes, rest] = [Math.floor(s / 3600), Math.floor((s % 3600) / 60), String(s % 60).padStart(2, '0')];
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

const openers = new Set<() => void>();
/** Lets any page open the softphone. */
export const openSoftphone = () => openers.forEach((open) => open());
export function onOpenSoftphone(open: () => void): () => void {
  openers.add(open);
  return () => openers.delete(open);
}

/** The simulated callers on the line, and the menu they hear. */
export interface Line {
  calls: Call[];
  menu: Tree;
  open: boolean;
}
export const useSimulator = () =>
  useQuery({ queryKey: ['simulator'], queryFn: () => api<Line>('/phone/simulate'), refetchInterval: 4_000 });

/** Every sequence of keys that ends somewhere: "2, then 1: Support › No connection". */
export function keyPaths(tree: Tree, menu = tree.start, keys = '', labels: string[] = []): { keys: string; label: string }[] {
  const options = tree.menus?.[menu]?.options ?? [];
  if (keys.length > 6) return [];
  return options.flatMap((o) => {
    const path = [...labels, o.label];
    return o.action === 'menu' && o.menu
      ? keyPaths(tree, o.menu, keys + o.digit, path)
      : [{ keys: keys + o.digit, label: path.join(' › ') }];
  });
}
