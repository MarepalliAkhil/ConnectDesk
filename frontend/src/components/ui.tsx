import {
  useId,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react';
import { CountUp } from './motion';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-highlight text-on-highlight shadow-card hover:shadow-glow hover:brightness-[1.04]',
  secondary: 'glass-pill text-ink shadow-card hover:border-primary hover:text-primary-strong',
  ghost: 'text-ink-soft hover:bg-ink/5',
  danger: 'bg-danger text-surface shadow-card hover:brightness-95',
};

// eslint-disable-next-line react-refresh/only-export-components -- class helper for Link buttons
export function buttonClass(variant: Variant = 'primary', extra = '') {
  return `press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition-[transform,box-shadow,background-color,border-color,color] duration-150 disabled:cursor-not-allowed disabled:opacity-60 ${VARIANTS[variant]} ${extra}`;
}

export function Button({
  variant = 'primary',
  className = '',
  type = 'button',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button type={type} className={buttonClass(variant, className)} {...props} />;
}

export function Card({
  children,
  className = '',
  as: As = 'section',
}: {
  children: ReactNode;
  className?: string;
  as?: 'section' | 'div' | 'article' | 'li';
}) {
  return <As className={`glass rounded-xl2 p-5 sm:p-6 ${className}`}>{children}</As>;
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-tight text-ink sm:text-[1.75rem] sm:leading-9">{title}</h1>
        {intro && <p className="mt-1 max-w-2xl text-muted">{intro}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

interface FieldShellProps {
  label: string;
  error?: string;
  hint?: string;
  children: (ids: { id: string; describedBy?: string; invalid: boolean }) => ReactNode;
  required?: boolean;
}

/** Labels up to this length float on the input's top edge; longer ones stay above it (no overlap). */
const FLOAT_LIMIT = 34;

function FieldShell({ label, error, hint, children, required }: FieldShellProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined;
  const floating = label.length <= FLOAT_LIMIT;
  const labelNode = (
    <label htmlFor={id} className={floating ? 'float-label' : 'text-sm font-medium text-ink'}>
      {label}
      {required && (
        <span className="text-danger" aria-hidden="true">
          {' '}
          *
        </span>
      )}
    </label>
  );
  return (
    <div className="flex flex-col gap-1.5">
      {floating ? (
        <div className="field mt-2">
          {labelNode}
          {children({ id, describedBy, invalid: Boolean(error) })}
        </div>
      ) : (
        <>
          {labelNode}
          {children({ id, describedBy, invalid: Boolean(error) })}
        </>
      )}
      {hint && (
        <p id={hintId} className="text-xs text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="field-error text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

const inputBase =
  'field-glass min-h-12 w-full rounded-xl border px-3 py-2.5 text-ink placeholder:text-muted/80 transition-shadow focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30';

export function TextField({
  label,
  error,
  hint,
  className = '',
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string; hint?: string }) {
  return (
    <FieldShell label={label} error={error} hint={hint} required={props.required}>
      {({ id, describedBy, invalid }) => (
        <input
          id={id}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={`${inputBase} ${invalid ? 'border-danger' : 'border-ink/15'} ${className}`}
          {...props}
        />
      )}
    </FieldShell>
  );
}

export function TextAreaField({
  label,
  error,
  hint,
  className = '',
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; error?: string; hint?: string }) {
  return (
    <FieldShell label={label} error={error} hint={hint} required={props.required}>
      {({ id, describedBy, invalid }) => (
        <textarea
          id={id}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={`${inputBase} min-h-32 ${invalid ? 'border-danger' : 'border-ink/15'} ${className}`}
          {...props}
        />
      )}
    </FieldShell>
  );
}

export function SelectField({
  label,
  error,
  hint,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; error?: string; hint?: string }) {
  return (
    <FieldShell label={label} error={error} hint={hint} required={props.required}>
      {({ id, describedBy, invalid }) => (
        <select
          id={id}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={`${inputBase} ${invalid ? 'border-danger' : 'border-ink/15'}`}
          {...props}
        >
          {children}
        </select>
      )}
    </FieldShell>
  );
}

const TONES = {
  neutral: 'bg-canvas-deep text-ink-soft',
  info: 'bg-primary-soft text-primary-strong',
  accent: 'bg-accent-soft text-accent',
  success: 'bg-success-soft text-success',
  warning: 'bg-warning-soft text-warning',
  danger: 'bg-danger-soft text-danger',
};
export type Tone = keyof typeof TONES;

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function Chip({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-full border border-ink/10 bg-surface px-2.5 py-1 text-xs font-medium text-ink-soft">
      {children}
    </span>
  );
}

export function PageLoader({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex min-h-40 flex-col gap-4 py-2">
      <span className="sr-only">{label}…</span>
      <span className="skeleton h-8 w-2/5" aria-hidden="true" />
      <span className="skeleton h-4 w-3/5" aria-hidden="true" />
      <span className="grid gap-3 sm:grid-cols-3" aria-hidden="true">
        <span className="skeleton h-24" />
        <span className="skeleton h-24" />
        <span className="skeleton h-24" />
      </span>
      <span className="skeleton h-40" aria-hidden="true" />
    </div>
  );
}

/**
 * An error message. With `onRetry` it is a loading failure (as opposed to an empty result, which is an
 * EmptyState) and offers "Try again", which reloads only what failed.
 */
export function ErrorNote({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  const box = 'animate-toast rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger shadow-card';
  if (!onRetry) {
    return (
      <div role="alert" className={box}>
        {children}
      </div>
    );
  }
  return (
    <div role="alert" className={`${box} flex flex-wrap items-center justify-between gap-x-4 gap-y-2`}>
      <div>{children}</div>
      <button
        type="button"
        onClick={onRetry}
        className="press inline-flex min-h-10 items-center rounded-xl border border-danger/40 bg-surface px-3 font-semibold text-danger hover:bg-danger-soft"
      >
        Try again
      </button>
    </div>
  );
}

export function SuccessNote({ children }: { children: ReactNode }) {
  return (
    <div
      role="status"
      className="animate-toast rounded-xl border border-success/30 bg-success-soft px-4 py-3 text-sm text-success shadow-card"
    >
      {children}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="glass rounded-xl2 px-6 py-10 text-center">
      <p className="font-display text-lg font-semibold text-ink">{title}</p>
      {children && <div className="mt-2 text-muted">{children}</div>}
    </div>
  );
}

export function Pager({
  page,
  hasNext,
  hasPrevious,
  onChange,
}: {
  page: number;
  hasNext: boolean;
  hasPrevious: boolean;
  onChange: (page: number) => void;
}) {
  if (!hasNext && !hasPrevious) return null;
  return (
    <nav aria-label="Pagination" className="mt-6 flex items-center justify-between">
      <Button variant="secondary" disabled={!hasPrevious} onClick={() => onChange(page - 1)}>
        Previous
      </Button>
      <span className="text-sm text-muted">Page {page}</span>
      <Button variant="secondary" disabled={!hasNext} onClick={() => onChange(page + 1)}>
        Next
      </Button>
    </nav>
  );
}

export function StatTile({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="glass h-full rounded-xl2 p-4">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-1 font-display text-3xl font-semibold tabular-nums text-ink">
        <CountUp value={value} />
      </p>
    </div>
  );
}

export interface Column<T> {
  label: string;
  cell: (row: T) => ReactNode;
  className?: string;
}

/** A table in a glass panel. It scrolls sideways inside the panel on small screens. */
export function DataTable<T extends { id: string }>({ caption, columns, rows }: { caption: string; columns: Column<T>[]; rows: T[] }) {
  return (
    <div className="glass overflow-x-auto rounded-xl2" role="region" aria-label={`${caption} (scrolls sideways)`} tabIndex={0}>
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="text-muted">
          <tr>
            {columns.map((c) => (
              <th key={c.label} scope="col" className="px-4 py-3 font-medium">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-t border-ink/10">
              {columns.map((c) => (
                <td key={c.label} className={`px-4 py-3 text-ink-soft ${c.className ?? ''}`}>
                  {c.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CheckboxField({
  label,
  hint,
  error,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode; hint?: string; error?: string }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="flex min-h-11 cursor-pointer items-start gap-3 py-1.5 text-sm text-ink">
        <input
          id={id}
          type="checkbox"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
          className="mt-0.5 h-5 w-5 shrink-0 accent-primary"
          {...props}
        />
        <span>{label}</span>
      </label>
      {hint && (
        <p id={`${id}-hint`} className="-mt-1 pl-8 text-xs text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="field-error text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
