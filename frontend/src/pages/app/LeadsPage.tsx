import { useDeferredValue, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { LeadScore } from '@/components/deskai/Coaching';
import { Icon } from '@/components/Icon';
import { ImportDialog, LeadDialog } from '@/components/sales/LeadForms';
import { SearchBox } from '@/components/SearchBox';
import { Badge, Button, Chip, DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, SelectField } from '@/components/ui';
import { api } from '@/lib/api';
import { useFilters } from '@/lib/desk';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { STAGES, useCampaigns, type Lead } from '@/lib/sales';
import type { Paginated } from '@/lib/types';

export function LeadsPage() {
  useDocumentTitle('Leads');
  const { user } = useAuth();
  const navigate = useNavigate();
  const { get, set, search, page } = useFilters();
  const query = useDeferredValue(search);
  const people = useCampaigns().data?.people ?? [];
  const [dialog, setDialog] = useState<'new' | 'import' | null>(null);
  const list = useQuery({
    queryKey: ['leads', query],
    queryFn: () => api<Paginated<Lead>>(`/leads${query ? `?${query}` : ''}`),
    placeholderData: (previous) => previous,
  });
  const may = (action: string) => can(user!.role, action);
  return (
    <>
      <PageHeader
        title="Leads"
        intro="People who may become customers."
        actions={
          <>
            {may('leads.create') && (
              <Button onClick={() => setDialog('new')}>
                <Icon name="plus" className="h-4 w-4" /> New lead
              </Button>
            )}
            {may('leads.import') && (
              <Button variant="secondary" onClick={() => setDialog('import')}>
                Import CSV
              </Button>
            )}
          </>
        }
      />
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchBox label="Name, company or number" value={get('q')} onSearch={(q) => set({ q })} />
        <SelectField label="Stage" value={get('stage')} onChange={(e) => set({ stage: e.target.value })}>
          <option value="">Any</option>
          {Object.entries(STAGES).map(([key, s]) => (
            <option key={key} value={key}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Owner" value={get('owner')} onChange={(e) => set({ owner: e.target.value })}>
          <option value="">Anyone</option>
          <option value="me">Me</option>
          <option value="none">Nobody</option>
          {people
            .filter((p) => p.id !== user!.id)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
        </SelectField>
        <SearchBox label="Tag" value={get('tag')} onSearch={(tag) => set({ tag })} />
        <SelectField label="Order" value={get('sort')} onChange={(e) => set({ sort: e.target.value })}>
          <option value="">Newest first</option>
          <option value="score">Highest lead score first</option>
        </SelectField>
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the leads.</ErrorNote>}
      {list.data?.results.length === 0 && <EmptyState title="No leads here">Add one, import a CSV file, or change the filters.</EmptyState>}
      {Boolean(list.data?.results.length) && (
        <>
          <p className="mb-2 text-sm text-muted">{list.data!.count} leads</p>
          <DataTable
            caption="Leads"
            rows={list.data!.results}
            columns={[
              {
                label: 'Name',
                cell: (l) => (
                  <>
                    <Link to={`/leads/${l.id}`} className="font-semibold text-primary-strong underline">
                      {l.name}
                    </Link>
                    <span className="block text-xs text-muted">{l.company}</span>
                  </>
                ),
              },
              { label: 'Phone', className: 'whitespace-nowrap tabular-nums', cell: (l) => l.phone },
              { label: 'Stage', cell: (l) => <Badge tone={STAGES[l.stage].tone}>{l.stage_label}</Badge> },
              {
                label: 'Score',
                cell: (l) => (
                  <span title={l.score_reasons.map((r) => r.text).join(', ')}>
                    <LeadScore score={l.score} />
                  </span>
                ),
              },
              { label: 'Source', cell: (l) => l.source },
              { label: 'Owner', cell: (l) => l.owner?.name ?? 'Nobody' },
              {
                label: 'Tags',
                cell: (l) => (
                  <span className="flex flex-wrap gap-1">
                    {l.tags.map((t) => (
                      <Chip key={t}>{t}</Chip>
                    ))}
                  </span>
                ),
              },
            ]}
          />
        </>
      )}
      {list.data && (
        <Pager
          page={page}
          hasNext={Boolean(list.data.next)}
          hasPrevious={Boolean(list.data.previous)}
          onChange={(n) => set({ page: String(n) })}
        />
      )}
      {dialog === 'new' && <LeadDialog onClose={() => setDialog(null)} onDone={(l) => navigate(`/leads/${l.id}`)} />}
      {dialog === 'import' && <ImportDialog onClose={() => setDialog(null)} />}
    </>
  );
}
