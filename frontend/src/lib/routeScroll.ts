import { useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigationType } from 'react-router-dom';

/**
 * Scroll position across page changes. `BrowserRouter` keeps the window where it was, so
 * a link far down one page used to open the next page part-way down. Now:
 * - a new page (link or redirect) opens at the top, or at its #hash target when it has one;
 * - Back and Forward return to where that page was left;
 * - the browser's own restoration is off, so a reload or first load does not jump on its own:
 *   a page without a hash starts at the top, one with a hash lands on that section.
 */
export function useRouteScroll() {
  const location = useLocation();
  const navigation = useNavigationType();
  const saved = useRef(new Map<string, number>());
  const previous = useRef<{ key: string; path: string } | null>(null);

  useLayoutEffect(() => {
    try {
      if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual';
    } catch {
      // some embedded browsers refuse; the effect below still runs
    }
  }, []);

  useLayoutEffect(() => {
    const before = previous.current;
    const path = location.pathname + location.search;
    previous.current = { key: location.key, path };
    // Only a change of page moves the window; a hash-only change (the scroll-spy rewriting
    // #section, or an in-page link) belongs to the page.
    if (before && before.path === path) return;
    if (before) saved.current.set(before.key, window.scrollY);
    const back = navigation === 'POP' ? saved.current.get(location.key) : undefined;
    if (back !== undefined) {
      // The page may still be loading (lazy chunk, data); try now and once more after layout.
      window.scrollTo(0, back);
      const frame = window.requestAnimationFrame(() => window.scrollTo(0, back));
      return () => window.cancelAnimationFrame(frame);
    }
    const id = decodeURIComponent(location.hash.slice(1));
    const target = id ? document.getElementById(id) : null;
    if (target?.scrollIntoView) target.scrollIntoView({ block: 'start' });
    else window.scrollTo(0, 0); // a hash target that has not rendered yet is handled by its page
    return undefined;
  }, [location.key, location.pathname, location.search, location.hash, navigation]);
}
