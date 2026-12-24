import { useEffect, useRef, type RefObject } from 'react';

/**
 * Phone overlays (the main menu, the For recruiters section list): only one is open at a time, and each
 * closes the same way. Opening one announces it; every other open overlay closes itself.
 */
const OPEN_EVENT = 'app-overlay-open';

export function announceOverlay(id: string): void {
  window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: id }));
}

type Options = {
  /** A stable id, unique per overlay. */
  id: string;
  open: boolean;
  /** `refocus` is true when focus should return to the toggle (Escape, X, outside tap). */
  onClose: (refocus: boolean) => void;
  /** The panel and the button that opens it: taps inside either do not count as "outside". */
  panelRef: RefObject<HTMLElement | null>;
  toggleRef: RefObject<HTMLElement | null>;
  /** Lock the page behind (the main menu); a small drop-down list leaves it scrollable. */
  lockScroll?: boolean;
  /** Close when this media query starts matching (the desktop layout takes over). */
  closeWhen?: string;
};

/**
 * Escape, a tap outside, another overlay opening and (optionally) the desktop breakpoint close it; focus
 * moves to the first link or button inside on open and back to the toggle on close.
 */
export function useOverlay({ id, open, onClose, panelRef, toggleRef, lockScroll = false, closeWhen }: Options): void {
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    if (!open) return;
    announceOverlay(id);
    const first = panelRef.current?.querySelector<HTMLElement>('a[href], button:not([disabled]), [tabindex="0"]');
    first?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        close.current(true);
      }
    };
    const onPointer = (event: Event) => {
      const target = event.target as Node;
      if (panelRef.current?.contains(target) || toggleRef.current?.contains(target)) return;
      close.current(true);
    };
    const onOther = (event: Event) => {
      if ((event as CustomEvent<string>).detail !== id) close.current(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('touchstart', onPointer, { passive: true });
    window.addEventListener(OPEN_EVENT, onOther);
    let query: MediaQueryList | null = null;
    const onQuery = () => {
      if (query?.matches) close.current(false);
    };
    if (closeWhen && typeof window.matchMedia === 'function') {
      query = window.matchMedia(closeWhen);
      query.addEventListener?.('change', onQuery);
    }
    const root = document.documentElement;
    const before = root.style.overflow;
    if (lockScroll) root.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('touchstart', onPointer);
      window.removeEventListener(OPEN_EVENT, onOther);
      query?.removeEventListener?.('change', onQuery);
      if (lockScroll) root.style.overflow = before;
    };
  }, [open, id, panelRef, toggleRef, lockScroll, closeWhen]);
}
