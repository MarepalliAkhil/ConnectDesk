import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, Pager } from '@/components/ui';
import { api, qs } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { AuditEntry, Paginated } from '@/lib/types';

export function AuditPage() {
  useDocumentTitle('Audit log');
  const [page, setPage] = useState(1);
  const log = useQuery({ queryKey: ['audit', page], queryFn: () => api<Paginated<AuditEntry>>(`/audit${qs({ page })}`) });
  return (
    <>
      <PageHeader title="Audit log" intro="Sign-ins, changes to people and settings, downloads and other sensitive actions." />
      {log.isPending && <PageLoader />}
      {log.isError && <ErrorNote onRetry={() => void log.refetch()}>We could not load the audit log.</ErrorNote>}
      {log.data?.results.length === 0 && <EmptyState title="Nothing recorded yet" />}
      {Boolean(log.data?.results.length) && (
        <DataTable
          caption="Audit events, newest first"
          rows={log.data!.results}
          columns={[
            { label: 'When', className: 'whitespace-nowrap', cell: (e) => formatTime(e.created_at) },
            { label: 'Action', cell: (e) => <span className="font-mono text-xs text-ink">{e.action}</span> },
            { label: 'By', cell: (e) => e.actor ?? 'System' },
            { label: 'On', cell: (e) => (e.target_type ? `${e.target_type} ${e.target_id.slice(0, 8)}` : '') },
          ]}
        />
      )}
      <Pager page={page} hasNext={Boolean(log.data?.next)} hasPrevious={Boolean(log.data?.previous)} onChange={setPage} />
    </>
  );
}
