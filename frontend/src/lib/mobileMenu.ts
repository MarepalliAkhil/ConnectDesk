import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useOverlay } from './overlay';

export const MENU_ID = 'site-menu';
/** Phones only: from 768 px the desktop navigation takes over and the menu closes itself. */
export const DESKTOP_QUERY = '(min-width: 768px)';

/**
 * The phone menu's state: closes on a route change and on the desktop breakpoint; focus goes back to the
 * toggle when it closes by Escape, X or a tap outside.
 */
export function useMobileMenu(id = MENU_ID) {
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    if (refocus) toggleRef.current?.focus();
  }, []);
  useEffect(() => setOpen(false), [pathname]);
  useOverlay({ id, open, onClose: close, panelRef, toggleRef, lockScroll: true, closeWhen: DESKTOP_QUERY });
  return { open, setOpen, close, toggleRef, panelRef, id };
}

/** One row in the phone menu: a big touch target with an icon. */
export const menuRowClass = (active = false) =>
  `flex min-h-12 items-center gap-3 rounded-xl px-3 text-base font-semibold ${
    active ? 'bg-primary-soft text-primary-strong' : 'text-ink hover:bg-ink/5'
  }`;
