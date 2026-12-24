import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '@/components/Dialog';
import { Badge, Button, DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, type Tone } from '@/components/ui';
import { api, errorText, qs } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { EmailLogEntry, Paginated } from '@/lib/types';

type Log = Paginated<EmailLogEntry> & { provider: string; counts: Record<string, number> };
const TONES: Record<string, Tone> = { sent: 'success', failed: 'danger', held: 'warning' };

export function EmailLogPage() {
  useDocumentTitle('Email log');
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<EmailLogEntry | null>(null);
  const log = useQuery({ queryKey: ['outbox', page], queryFn: () => api<Log>(`/outbox${qs({ page })}`) });
  const retry = useMutation({
    mutationFn: (id: string) => api<EmailLogEntry>(`/outbox/${id}/retry`, { method: 'POST' }),
    onSuccess: (entry) => {
      setOpen(entry);
      void client.invalidateQueries({ queryKey: ['outbox'] });
    },
  });
  return (
    <>
      <PageHeader
        title="Email log"
        intro={
          log.data?.provider === 'console'
            ? 'Emails are only written to the server’s console now. Set EMAIL_PROVIDER to send them.'
            : 'Every email your organisation caused, and whether it arrived.'
        }
      />
      {log.isPending && <PageLoader />}
      {log.isError && <ErrorNote onRetry={() => void log.refetch()}>We could not load the email log.</ErrorNote>}
      {log.data?.results.length === 0 && <EmptyState title="No emails yet">Invites and activity emails appear here.</EmptyState>}
      {Boolean(log.data?.results.length) && (
        <DataTable
          caption="Emails, newest first"
          rows={log.data!.results}
          columns={[
            { label: 'When', className: 'whitespace-nowrap', cell: (e) => formatTime(e.created_at) },
            { label: 'To', cell: (e) => e.to_email },
            {
              label: 'Subject',
              cell: (e) => (
                <button
                  type="button"
                  className="text-left font-semibold text-primary-strong underline"
                  onClick={() => {
                    retry.reset();
                    setOpen(e);
                  }}
                >
                  {e.subject}
                </button>
              ),
            },
            { label: 'Status', cell: (e) => <Badge tone={TONES[e.status]}>{e.status_label}</Badge> },
          ]}
        />
      )}
      <Pager page={page} hasNext={Boolean(log.data?.next)} hasPrevious={Boolean(log.data?.previous)} onChange={setPage} />
      {open && (
        <Dialog title={open.subject} description={`To ${open.to_email}`} onClose={() => setOpen(null)}>
          <div className="flex flex-col gap-4 text-sm">
            <p className="flex flex-wrap items-center gap-2 text-ink-soft">
              <Badge tone={TONES[open.status]}>{open.status_label}</Badge>
              {open.sent_at ? `Sent ${formatTime(open.sent_at)}` : `Attempts: ${open.attempts}`}
            </p>
            {(open.last_error || open.hold_reason) && <p className="break-words text-ink-soft">{open.last_error || open.hold_reason}</p>}
            <p className="whitespace-pre-line break-words rounded-xl bg-canvas p-4 text-ink">{open.body}</p>
            {retry.isError && <ErrorNote>{errorText(retry.error)}</ErrorNote>}
            {open.status === 'failed' && (
              <Button className="self-start" disabled={retry.isPending} onClick={() => retry.mutate(open.id)}>
                Send again
              </Button>
            )}
          </div>
        </Dialog>
      )}
    </>
  );
}
