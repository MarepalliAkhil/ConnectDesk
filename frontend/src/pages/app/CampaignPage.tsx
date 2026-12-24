import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Icon } from '@/components/Icon';
import { AddLeadsDialog, CampaignDialog } from '@/components/sales/CampaignDialog';
import { ProgressBar } from '@/components/sales/ProgressBar';
import { Badge, Button, Card, DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, SelectField } from '@/components/ui';
import { api, qs } from '@/lib/api';
import { useFilters } from '@/lib/desk';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import type { Campaign, CampaignEntry } from '@/lib/sales';
import type { Paginated } from '@/lib/types';

const STATUS = { waiting: 'Waiting', done: 'Finished', skipped: 'Skipped' };

export function CampaignPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { get, set, page } = useFilters();
  const status = get('status');
  const [dialog, setDialog] = useState<'edit' | 'leads' | null>(null);
  const data = useQuery({
    queryKey: ['campaign', id, status, page],
    queryFn: () => api<Paginated<CampaignEntry> & { campaign: Campaign }>(`/campaigns/${id}${qs({ status, page })}`),
    placeholderData: (previous) => previous,
  });
  const c = data.data?.campaign;
  useDocumentTitle(c?.name);
  if (data.isPending) return <PageLoader />;
  if (!data.data || !c) return <ErrorNote onRetry={() => void data.refetch()}>We could not open this campaign.</ErrorNote>;
  const manage = can(user!.role, 'campaigns.manage');
  const calls = c.active && c.reps.some((r) => r.id === user!.id) && can(user!.role, 'dialer.use');
  return (
    <>
      <Link to="/campaigns" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Campaigns
      </Link>
      <PageHeader
        title={c.name}
        intro={<Badge tone={c.active ? 'success' : 'neutral'}>{c.active ? 'Running' : 'Switched off'}</Badge>}
        actions={
          <>
            {calls && (
              <Button onClick={() => navigate(`/calling?campaign=${c.id}`)}>
                <Icon name="phone" className="h-4 w-4" /> Go to the dialer
              </Button>
            )}
            {manage && (
              <>
                <Button variant="secondary" onClick={() => setDialog('leads')}>
                  Add leads
                </Button>
                <Button variant="secondary" onClick={() => setDialog('edit')}>
                  Edit
                </Button>
              </>
            )}
          </>
        }
      />
      <div className="mb-6 grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-display text-lg font-semibold text-ink">Progress</h2>
          <ProgressBar name={c.name} progress={c.progress} />
          <p className="mt-3 text-sm text-ink-soft">
            Calls from {c.window_start} to {c.window_end} in the time zone of each lead.
          </p>
          <p className="mt-1 text-sm text-ink-soft">Who calls: {c.reps.map((r) => r.name).join(', ') || 'nobody yet'}.</p>
        </Card>
        <Card>
          <h2 className="mb-3 font-display text-lg font-semibold text-ink">Script</h2>
          <p className="whitespace-pre-line break-words text-sm text-ink-soft">{c.script || 'None.'}</p>
        </Card>
      </div>
      <div className="mb-4 max-w-xs">
        <SelectField label="Show" value={status} onChange={(e) => set({ status: e.target.value })}>
          <option value="">All leads</option>
          {Object.entries(STATUS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </SelectField>
      </div>
      {data.data.results.length ? (
        <DataTable
          caption="Leads of the campaign"
          rows={data.data.results}
          columns={[
            {
              label: 'Lead',
              cell: (e) => (
                <Link to={`/leads/${e.lead.id}`} className="font-semibold text-primary-strong underline">
                  {e.lead.name}
                </Link>
              ),
            },
            { label: 'Phone', className: 'whitespace-nowrap tabular-nums', cell: (e) => e.lead.phone },
            { label: 'Rep', cell: (e) => e.rep ?? 'Nobody' },
            { label: 'Stage', cell: (e) => e.stage_label },
            { label: 'Calls', className: 'tabular-nums', cell: (e) => e.attempts },
            {
              label: 'Status',
              cell: (e) => (
                <>
                  <span className="font-medium text-ink">{STATUS[e.status]}</span>
                  {e.status !== 'done' && e.skip_reason && <span className="block text-xs">{e.skip_reason}</span>}
                  {e.status === 'waiting' && e.next_try_at && <span className="block text-xs">Again {formatTime(e.next_try_at)}</span>}
                </>
              ),
            },
          ]}
        />
      ) : (
        <EmptyState title="No leads here" />
      )}
      <Pager
        page={page}
        hasNext={Boolean(data.data.next)}
        hasPrevious={Boolean(data.data.previous)}
        onChange={(n) => set({ page: String(n) })}
      />
      {dialog === 'edit' && <CampaignDialog campaign={c} onClose={() => setDialog(null)} onDone={() => setDialog(null)} />}
      {dialog === 'leads' && <AddLeadsDialog campaign={c} onClose={() => setDialog(null)} />}
    </>
  );
}
