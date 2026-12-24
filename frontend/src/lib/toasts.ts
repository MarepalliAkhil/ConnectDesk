/** A tiny store for live notification toasts (filled by the WebSocket, shown by LiveToasts). */
export interface LiveToast {
  id: string;
  title: string;
  body: string;
  link: string;
}

type Listener = (toast: LiveToast) => void;
const listeners = new Set<Listener>();

export function pushToast(toast: LiveToast): void {
  listeners.forEach((listener) => listener(toast));
}

export function onToast(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const MAX_TOASTS = 3;
export const TOAST_MS = 6_000;
