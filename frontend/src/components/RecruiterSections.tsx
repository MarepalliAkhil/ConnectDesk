import { useCallback, useId, useRef, useState, type ReactNode } from 'react';
import type { PageSection } from '@/lib/sectionSpy';
import { useStill } from '@/lib/appearance';
import { useOverlay } from '@/lib/overlay';
import { Icon } from './Icon';
import { Chip } from './ui';

/**
 * Building blocks of the For recruiters page: the section shell, the left section menu
 * with scroll-spy, the phone section bar and the architecture diagram drawn in code.
 */
export function SectionMenu({
  sections,
  active,
  onPick,
}: {
  sections: readonly PageSection[];
  active: string;
  onPick: (id: string) => void;
}) {
  return (
    <nav aria-label="On this page" className="hidden lg:block">
      <ul className="glass-panel sticky top-24 flex flex-col gap-0.5 rounded-xl2 p-2">
        {sections.map((s) => (
          <li key={s.id}>
            <a
              href={`#${s.id}`}
              onClick={() => onPick(s.id)}
              aria-current={active === s.id ? 'location' : undefined}
              className={`relative block rounded-lg py-2 pl-4 pr-3 text-sm font-medium transition-colors ${
                active === s.id ? 'bg-primary-soft text-primary-strong' : 'text-ink-soft hover:bg-ink/5 hover:text-ink'
              }`}
            >
              {active === s.id && <span aria-hidden="true" className="absolute inset-y-2 left-1 w-1 rounded-full bg-highlight" />}
              {s.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/**
 * Phones and tablets: a sticky bar right under the floating top bar. The middle is a pill ("2 of 6 ·
 * Features") that opens the list of all sections; Previous and Next are small icon buttons.
 */
export function SectionBar({
  sections,
  active,
  onPick,
}: {
  sections: readonly PageSection[];
  active: string;
  onPick: (id: string) => void;
}) {
  const still = useStill();
  const listId = useId();
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    if (refocus) toggleRef.current?.focus();
  }, []);
  useOverlay({ id: 'section-list', open, onClose: close, panelRef, toggleRef, closeWhen: '(min-width: 1024px)' });
  const i = Math.max(
    0,
    sections.findIndex((s) => s.id === active),
  );
  const jump = (id: string) => {
    onPick(id);
    document.getElementById(id)?.scrollIntoView?.({ block: 'start', behavior: still ? 'auto' : 'smooth' });
  };
  const go = (n: number) => jump(sections[Math.max(0, Math.min(sections.length - 1, n))].id);
  return (
    <div
      className="section-bar section-sticky glass-strong sticky z-10 mb-6 flex items-center gap-1 rounded-xl2 px-1.5 py-1 lg:hidden"
      data-testid="section-bar"
    >
      <button
        type="button"
        onClick={() => go(i - 1)}
        disabled={i === 0}
        aria-label="Previous section"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-primary-strong hover:bg-ink/5 disabled:opacity-40"
      >
        <Icon name="chevronLeft" className="h-5 w-5" />
      </button>
      <div className="min-w-0 flex-1">
        <button
          ref={toggleRef}
          type="button"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          onClick={() => setOpen((v) => !v)}
          data-testid="section-toggle"
          className="flex min-h-11 w-full items-center justify-center gap-1.5 rounded-xl px-2 text-sm hover:bg-ink/5"
        >
          <span className="min-w-0 truncate">
            <span className="font-semibold tabular-nums text-ink">
              {i + 1} of {sections.length}
            </span>
            <span className="text-ink-soft"> · {sections[i].label}</span>
          </span>
          <span className="sr-only">, choose a section</span>
          <Icon
            name="chevronDown"
            className={`h-4 w-4 shrink-0 text-primary-strong motion-safe:transition-transform ${open ? 'rotate-180' : ''}`}
          />
        </button>
        {open && (
          <div
            ref={panelRef}
            id={listId}
            data-testid="section-list"
            className="section-list glass-strong absolute inset-x-0 top-full z-30 mt-2 max-h-[min(60vh,28rem)] overflow-y-auto overscroll-contain rounded-xl2 p-1.5 shadow-lift motion-safe:animate-[menu_160ms_ease-out]"
          >
            <nav aria-label="Sections">
              <ul className="flex flex-col gap-0.5">
                {sections.map((s, n) => (
                  <li key={s.id}>
                    <a
                      href={`#${s.id}`}
                      aria-current={active === s.id ? 'location' : undefined}
                      onClick={(event) => {
                        event.preventDefault();
                        close(false);
                        jump(s.id);
                      }}
                      className={`flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium ${
                        active === s.id ? 'bg-primary-soft text-primary-strong' : 'text-ink hover:bg-ink/5'
                      }`}
                    >
                      <span className="w-5 text-right tabular-nums text-muted">{n + 1}</span>
                      {s.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
          </div>
        )}
      </div>
      <button
        type="button"
        onClick={() => go(i + 1)}
        disabled={i === sections.length - 1}
        aria-label="Next section"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-primary-strong hover:bg-ink/5 disabled:opacity-40"
      >
        <Icon name="chevronRight" className="h-5 w-5" />
      </button>
    </div>
  );
}

export function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-heading`} className="section-anchor border-t border-ink/10 pt-10 first:border-t-0 first:pt-0">
      <h2 id={`${id}-heading`} className="font-display text-2xl font-semibold text-ink sm:text-3xl">
        {title}
      </h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

export interface Layer {
  title: string;
  items: string[];
  /** How this layer talks to the next one. */
  link?: string;
}

/** The architecture as boxes and arrows in HTML: readable by screen readers as nested lists. */
export function ArchitectureDiagram({ layers, caption }: { layers: Layer[]; caption: string }) {
  return (
    <figure className="glass rounded-xl2 p-4">
      <ol className="flex flex-col items-stretch gap-2" aria-label="Layers, top to bottom">
        {layers.map((layer) => (
          <li key={layer.title} className="flex flex-col items-center gap-2">
            <div className="w-full rounded-xl border border-ink/15 bg-canvas p-3">
              <p className="font-semibold text-ink">{layer.title}</p>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {layer.items.map((item) => (
                  <li key={item}>
                    <Chip>{item}</Chip>
                  </li>
                ))}
              </ul>
            </div>
            {layer.link && (
              <p className="text-xs font-semibold text-muted">
                <span aria-hidden="true">↓ </span>
                {layer.link}
              </p>
            )}
          </li>
        ))}
      </ol>
      <figcaption className="mt-3 text-sm text-muted">{caption}</figcaption>
    </figure>
  );
}
