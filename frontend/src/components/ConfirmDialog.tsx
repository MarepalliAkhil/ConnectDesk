import type { ReactNode } from 'react';
import { Dialog } from './Dialog';
import { Button, ErrorNote } from './ui';

/** "Are you sure?" with OK and Cancel, for anything that cannot be undone. */
export function ConfirmDialog({
  title,
  children,
  okLabel = 'OK',
  busy,
  error,
  danger,
  okDisabled,
  onConfirm,
  onCancel,
}: {
  title: string;
  children?: ReactNode;
  okLabel?: string;
  busy?: boolean;
  error?: string;
  danger?: boolean;
  /** OK stays disabled until the form inside is complete (a reason, a date). */
  okDisabled?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog title={title} onClose={onCancel}>
      <div className="flex flex-col gap-4">
        {children && <div className="text-sm text-ink-soft">{children}</div>}
        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex gap-2">
          <Button
            variant={danger ? 'danger' : 'primary'}
            onClick={onConfirm}
            disabled={busy || okDisabled}
            data-autofocus={okDisabled ? undefined : true}
          >
            {busy ? 'Working…' : okLabel}
          </Button>
          <Button variant="ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
