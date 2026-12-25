import { LazyMotion, m, MotionConfig, useAnimationControls } from 'framer-motion';
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { useStill } from '@/lib/appearance';

/*
 * All animation lives here (framer-motion, loaded after the first paint through LazyMotion):
 * - transform and opacity only; short (150-400 ms); nothing large and blurred moves continuously;
 * - with "Reduce motion" (Profile) or the OS setting, everything renders in its final state at once.
 */

/** App-wide: framer-motion follows the same switch as the CSS (`html.still`). */
export function MotionRoot({ children }: { children: ReactNode }) {
  const still = useStill();
  return (
    <LazyMotion features={loadFeatures} strict>
      <MotionConfig reducedMotion={still ? 'always' : 'never'}>{children}</MotionConfig>
    </LazyMotion>
  );
}

// The animation engine is its own file, fetched after the first paint: a page shows before it arrives.
const loadFeatures = () => import('./motionFeatures').then((module) => module.default);

/** Fade and slight slide when the route changes (the page is not remounted). */
export function PageTransition({ id, children }: { id: string; children: ReactNode }) {
  const still = useStill();
  const controls = useAnimationControls();
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    if (still) return;
    void controls.start({ opacity: [0, 1], y: [8, 0], transition: { duration: 0.24, ease: 'easeOut' } });
  }, [id, still, controls]);
  return <m.div animate={controls}>{children}</m.div>;
}

const canObserve = () => typeof window !== 'undefined' && 'IntersectionObserver' in window;

/**
 * True once the element has been on screen. Only watches when the browser has IntersectionObserver and
 * `enabled` is on; otherwise it never fires (callers then show the final state straight away).
 */
function useSeen(ref: RefObject<Element | null>, enabled: boolean, margin = '0px') {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!enabled || seen || !el || !canObserve()) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setSeen(true);
          observer.disconnect();
        }
      },
      { rootMargin: margin },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, enabled, seen, margin]);
  return seen;
}

/** Reveals its content as it enters the viewport (once); `index` staggers siblings. */
export function Reveal({
  children,
  index = 0,
  className,
  as = 'div',
}: {
  children: ReactNode;
  index?: number;
  className?: string;
  as?: 'div' | 'li' | 'section';
}) {
  const still = useStill();
  const Tag = m[as];
  if (still || !canObserve()) {
    const Plain = as;
    return <Plain className={className}>{children}</Plain>;
  }
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y: 14 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '0px 0px -40px 0px' }}
      transition={{ duration: 0.36, ease: 'easeOut', delay: Math.min(index, 8) * 0.05 }}
    >
      {children}
    </Tag>
  );
}

/** A KPI number that counts up the first time it is seen. Text that is not a number is shown as is. */
export function CountUp({ value }: { value: number | string }) {
  const still = useStill();
  const ref = useRef<HTMLSpanElement>(null);
  const target = typeof value === 'number' ? value : null;
  const seen = useSeen(ref, !still && target !== null);
  const [shown, setShown] = useState<number | null>(still || target === null || !canObserve() ? target : 0);

  useEffect(() => {
    if (target === null || still || !canObserve()) {
      setShown(target);
      return;
    }
    if (!seen) return;
    // A short ease-out count, drawn with the browser's own frames.
    const duration = Math.min(1.2, 0.4 + Math.log10(Math.abs(target) + 1) * 0.3) * 1000;
    const started = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - started) / duration);
      const v = target * (1 - (1 - t) ** 3);
      setShown(Number.isInteger(target) ? Math.round(v) : Math.round(v * 10) / 10);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, seen, still]);

  if (target === null) return <span ref={ref}>{value}</span>;
  return <span ref={ref}>{String(shown ?? target)}</span>;
}

/**
 * Mounts its content the first time it scrolls into view (charts then draw in where they are seen).
 * Keeps the space while waiting, so nothing shifts. With "Reduce motion" it mounts at once.
 */
export function WhenVisible({ children, className }: { children: ReactNode; className?: string }) {
  const still = useStill();
  const ref = useRef<HTMLDivElement>(null);
  const seen = useSeen(ref, !still, '0px 0px -60px 0px');
  const show = still || !canObserve() || seen;
  return (
    <div ref={ref} className={className}>
      {show ? children : null}
    </div>
  );
}

/** Modal panel: dimmed backdrop fades in, the panel scales in slightly. */
export function ModalBackdrop({ onClick }: { onClick: () => void }) {
  const still = useStill();
  return (
    <m.div
      className="absolute inset-0 bg-night/60"
      aria-hidden="true"
      onClick={onClick}
      initial={still ? false : { opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.18 }}
    />
  );
}

/**
 * Wraps a modal panel. Give it the panel's position (`className`): a moving element becomes the
 * containing block of `fixed` children while it animates, so the panel itself should not be `fixed`.
 */
export function ModalPanel({
  children,
  from = 'center',
  className,
}: {
  children: ReactNode;
  from?: 'center' | 'right' | 'bottom';
  className?: string;
}) {
  const still = useStill();
  const start = from === 'right' ? { opacity: 0, x: 24 } : from === 'bottom' ? { opacity: 0, y: 24 } : { opacity: 0, scale: 0.96 };
  return (
    <m.div
      className={className}
      initial={still ? false : start}
      animate={{ opacity: 1, x: 0, y: 0, scale: 1 }}
      transition={{ duration: 0.2, ease: 'easeOut' }}
    >
      {children}
    </m.div>
  );
}
