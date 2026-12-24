import { useEffect, useRef } from 'react';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { api } from './api';
import { pushToast } from './toasts';

export interface LiveEvent {
  id: string;
  title: string;
  kind: string;
  body?: string;
  link?: string;
  /** Arrived during the person's quiet hours: the bell updates, no toast. */
  held?: boolean;
}

/**
 * One WebSocket per signed-in session. Gets a single-use ticket first (Vercel
 * cannot proxy sockets, so production connects straight to the Render host from
 * vercel.json, or VITE_WS_URL when set). Reconnects quietly; pages also poll, so nothing breaks
 * when sockets are unavailable.
 */
export function useLiveEvents(onEvent: (event: LiveEvent) => void, enabled = true): void {
  useSocket(() => api<{ ticket: string }>('/realtime/ticket', { method: 'POST' }), onEvent, enabled);
}

/** The socket itself, for whoever can get a ticket: people signed in, and a visitor in the chat widget. */
export function useSocket<T>(getTicket: () => Promise<{ ticket: string }>, onEvent: (event: T) => void, enabled = true): void {
  const handler = useRef(onEvent);
  handler.current = onEvent;
  const ticketFor = useRef(getTicket);
  ticketFor.current = getTicket;
  useEffect(() => {
    if (!enabled || typeof WebSocket === 'undefined') return;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const connect = async () => {
      try {
        const { ticket } = await ticketFor.current();
        if (stopped) return;
        const base =
          (import.meta.env.VITE_WS_URL as string | undefined) ||
          (import.meta.env.PROD ? __RENDER_WS_ORIGIN__ : '') ||
          `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`;
        socket = new WebSocket(`${base}/ws/notifications?ticket=${encodeURIComponent(ticket)}`);
        socket.onmessage = (message) => {
          try {
            handler.current(JSON.parse(String(message.data)) as T);
          } catch {
            /* ignore malformed frames */
          }
        };
        socket.onclose = () => {
          if (!stopped) timer = setTimeout(connect, 5_000);
        };
      } catch {
        if (!stopped) timer = setTimeout(connect, 20_000);
      }
    };
    void connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [enabled]);
}

/** The call centre's own queries (lib/calls.ts, lib/sales.ts), as a live event refreshes them. */
const CALL_QUERIES = ['phone', 'phone-home', 'sales-home', 'calls', 'callbacks', 'wallboard', 'simulator', 'dialer', 'follow-ups'];

export function refreshCalls(client: QueryClient): void {
  for (const key of CALL_QUERIES) void client.invalidateQueries({ queryKey: [key] });
}

const DESK_QUERIES = ['home', 'inbox', 'conversation', 'tickets', 'ticket', 'contact'];

/** After a change to a conversation, a ticket or a call: everything that shows them loads again. */
export function refreshDesk(client: QueryClient): void {
  for (const key of DESK_QUERIES) void client.invalidateQueries({ queryKey: [key] });
}

/** Mounted once in the app shell: turns live events into cache refreshes. */
export function useLiveInvalidation(enabled: boolean): void {
  const client = useQueryClient();
  useLiveEvents((event) => {
    if (event.kind === 'calls_changed' || event.kind === 'call_ringing') return refreshCalls(client);
    refreshDesk(client);
    if (event.kind === 'desk_changed') return; // lists reload quietly; there is nothing to announce
    void client.invalidateQueries({ queryKey: ['notifications'] });
    void client.invalidateQueries({ queryKey: ['dashboard'] });
    // No toast about the page the person is looking at: the message is already in front of them.
    if (event.id && event.title && !event.held && event.link !== window.location.pathname) {
      pushToast({ id: event.id, title: event.title, body: event.body ?? '', link: event.link ?? '' });
    }
  }, enabled);
}
