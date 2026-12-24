import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';

/** The For recruiters page's scroll-spy and hash hooks. */
export interface PageSection {
  id: string;
  label: string;
}

/** The section named by the address bar's #hash, if it is one of these sections. */
function hashSection(sections: readonly PageSection[], hash: string): string | null {
  const id = decodeURIComponent(hash.slice(1));
  return sections.some((s) => s.id === id) ? id : null;
}

/**
 * Which section the reader is in, from real positions rather than an observer band:
 * - at the very top, the first section; at the very bottom, the last (it can never scroll up to the line);
 * - otherwise the last section whose top has passed a reading line just below the sticky navbar
 *   and section bar. That offset is each section's own `scroll-margin-top` (--section-anchor in
 *   index.css), so it follows the phone and desktop layouts without a second copy of the numbers.
 */
export function activeSectionAt(sections: readonly PageSection[]): string {
  const first = sections[0].id;
  const last = sections[sections.length - 1].id;
  const doc = document.documentElement;
  const y = window.scrollY;
  if (y <= 2) return first;
  if (doc.scrollHeight > window.innerHeight + 2 && window.innerHeight + y >= doc.scrollHeight - 2) return last;
  let current = first;
  for (const s of sections) {
    const el = document.getElementById(s.id);
    if (!el) continue;
    const anchor = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
    // A section counts once its top is within a fifth of the readable height below the bars.
    const line = anchor + Math.max(8, (window.innerHeight - anchor) * 0.2);
    if (el.getBoundingClientRect().top <= line) current = s.id;
    else break;
  }
  return current;
}

/** Scroll-spy: the section being read is active, and the address bar's #hash follows it. */
export function useActiveSection(sections: readonly PageSection[]): [string, (id: string) => void] {
  // First load: a #hash names the section from the start; without one the page starts at the top.
  const { hash } = useLocation();
  const [active, setActive] = useState<string>(() => hashSection(sections, hash) ?? sections[0].id);
  // While a picked section scrolls into view, the sections it passes do not flash in the bar.
  const pickedUntil = useRef(0);
  useEffect(() => {
    // Browsers deliver scroll events at most once a frame, so each one recomputes directly.
    const update = () => {
      if (Date.now() < pickedUntil.current) return;
      setActive(activeSectionAt(sections));
    };
    const release = () => {
      pickedUntil.current = 0;
      update();
    };
    // Compute only once layout has settled: two frames after mount (with a timer as a fallback
    // where frames are paused, as in a background tab), then after fonts load, so a late layout
    // shift cannot report a section the reader is not in. With a #hash the page's own jump runs
    // first (useScrollToHash), so the settled position is that section.
    let settle = 0;
    const first = window.requestAnimationFrame(() => {
      settle = window.requestAnimationFrame(update);
    });
    const fallback = window.setTimeout(update, 150);
    void document.fonts?.ready.then(update);
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    window.addEventListener('scrollend', release);
    return () => {
      window.cancelAnimationFrame(first);
      window.cancelAnimationFrame(settle);
      window.clearTimeout(fallback);
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', update);
      window.removeEventListener('scrollend', release);
    };
  }, [sections]);
  // replaceState, not pushState: scrolling must not fill the Back button's history. Only after the person
  // scrolls or picks a section, so opening /for-recruiters#contact is not rewritten before it lands.
  const interacted = useRef(false);
  useEffect(() => {
    const mark = () => {
      interacted.current = true;
    };
    window.addEventListener('wheel', mark, { passive: true });
    window.addEventListener('touchmove', mark, { passive: true });
    window.addEventListener('keydown', mark);
    return () => {
      window.removeEventListener('wheel', mark);
      window.removeEventListener('touchmove', mark);
      window.removeEventListener('keydown', mark);
    };
  }, []);
  useEffect(() => {
    if (!interacted.current || window.location.hash === `#${active}`) return;
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${window.location.search}#${active}`);
  }, [active]);
  const pick = useCallback(
    (id: string) => {
      interacted.current = true;
      setActive(id);
      // Hold the picked section until the jump ends (scrollend), or at most 1.2 s where that event
      // does not exist; then the position decides again.
      pickedUntil.current = Date.now() + 1200;
      window.setTimeout(() => {
        if (Date.now() >= pickedUntil.current) setActive(activeSectionAt(sections));
      }, 1250);
    },
    [sections],
  );
  return [active, pick];
}

/** Opening /for-recruiters#security lands on that section (the router does not scroll to a hash). */
export function useScrollToHash() {
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (!id) return;
    const timer = window.setTimeout(() => document.getElementById(id)?.scrollIntoView?.({ block: 'start' }), 60);
    return () => window.clearTimeout(timer);
  }, []);
}
