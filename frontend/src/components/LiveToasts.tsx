import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MAX_TOASTS, onToast, TOAST_MS, type LiveToast } from '@/lib/toasts';
import { Icon } from './Icon';

/** One toast: hides itself after 6 s, but not while the pointer is over it or it has keyboard focus. */
function Toast({ toast, onClose }: { toast: LiveToast; onClose: () => void }) {
  const navigate = useNavigate();
  const [paused, setPaused] = useState(false);
  const left = useRef(TOAST_MS);
  useEffect(() => {
    if (paused) return;
    const started = Date.now();
    const timer = setTimeout(onClose, left.current);
    return () => {
      clearTimeout(timer);
      left.current = Math.max(1_000, left.current - (Date.now() - started));
    };
  }, [paused, onClose]);
  return (
    <li
      className="glass-strong animate-toast pointer-events-auto flex items-start gap-3 rounded-xl2 p-3 shadow-lift"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
      data-testid="live-toast"
    >
      <span aria-hidden="true" className="mt-0.5 text-primary-strong">
        <Icon name="bell" />
      </span>
      <button
        type="button"
        className="min-w-0 flex-1 text-left"
        onClick={() => {
          onClose();
          navigate(toast.link || '/notifications');
        }}
      >
        <span className="block text-sm font-semibold text-ink">{toast.title}</span>
        {toast.body && <span className="mt-0.5 line-clamp-2 block text-xs text-ink-soft">{toast.body}</span>}
      </button>
      <button type="button" className="icon-btn -mr-1 -mt-1 h-8 w-8" aria-label={`Dismiss: ${toast.title}`} onClick={onClose}>
        <Icon name="close" />
      </button>
    </li>
  );
}

/**
 * Live notification toasts. Glass, top right on desktop and across the top on phones; at most
 * three (the oldest goes first); each opens its page. The list is a polite live region, so screen
 * readers announce new ones without moving focus. Items held by quiet hours never reach here (the
 * bell count still updates).
 */
export function LiveToasts() {
  const [toasts, setToasts] = useState<LiveToast[]>([]);
  useEffect(
    () => onToast((toast) => setToasts((list) => (list.some((t) => t.id === toast.id) ? list : [...list, toast].slice(-MAX_TOASTS)))),
    [],
  );
  return (
    <ol
      aria-live="polite"
      aria-label="New notifications"
      className="pointer-events-none fixed inset-x-2 top-2 z-[70] flex flex-col gap-2 md:inset-x-auto md:right-4 md:top-20 md:w-96"
    >
      {toasts.map((t) => (
        <Toast key={t.id} toast={t} onClose={() => setToasts((list) => list.filter((x) => x.id !== t.id))} />
      ))}
    </ol>
  );
}
