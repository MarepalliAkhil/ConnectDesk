import { useEffect, useId, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Icon } from './Icon';
import { ModalBackdrop, ModalPanel } from './motion';

// Only the topmost open dialog reacts to Escape.
const openDialogs: string[] = [];

/** Modal dialog: labelled, traps nothing fancy but moves focus in, Esc closes, focus returns. */
export function Dialog({
  title,
  onClose,
  children,
  variant = 'center',
  description,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  variant?: 'center' | 'drawer';
  description?: string;
  /** A wider centred panel (side-by-side comparisons). */
  wide?: boolean;
}) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    opener.current = document.activeElement;
    const first = panel.current?.querySelector<HTMLElement>('[data-autofocus], button, select, input, textarea, a[href]');
    first?.focus();
    openDialogs.push(id);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && openDialogs[openDialogs.length - 1] === id) {
        event.preventDefault();
        close.current();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      openDialogs.splice(openDialogs.indexOf(id), 1);
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, [id]);

  const drawer = variant === 'drawer';
  // Rendered at the end of <body>: inside a card, a later card (or a drawer's glass) would paint over it.
  return createPortal(
    <div className="fixed inset-0 z-50">
      <ModalBackdrop onClick={onClose} />
      <ModalPanel
        from={drawer ? 'right' : 'center'}
        className={
          drawer
            ? 'absolute inset-y-0 right-0 w-full max-w-2xl'
            : `relative mx-auto mt-[8vh] w-[calc(100%-2rem)] ${wide ? 'max-w-4xl' : 'max-w-lg'}`
        }
      >
        <div
          ref={panel}
          role="dialog"
          aria-modal="true"
          aria-labelledby={`${id}-title`}
          aria-describedby={description ? `${id}-desc` : undefined}
          className={`glass p-5 shadow-lift sm:p-6 ${drawer ? 'h-full overflow-y-auto rounded-none sm:rounded-l-xl2' : 'max-h-[84vh] overflow-y-auto rounded-xl2'}`}
        >
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 id={`${id}-title`} className="font-display text-xl font-semibold text-ink">
                {title}
              </h2>
              {description && (
                <p id={`${id}-desc`} className="mt-1 text-sm text-muted">
                  {description}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-ink-soft hover:bg-ink/5"
            >
              <Icon name="close" />
            </button>
          </div>
          {children}
        </div>
      </ModalPanel>
    </div>,
    document.body,
  );
}
