import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Icon } from '@/components/Icon';
import { CampaignDialog } from '@/components/sales/CampaignDialog';
import { ProgressBar } from '@/components/sales/ProgressBar';
import { Badge, Button, EmptyState, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { useCampaigns } from '@/lib/sales';

export function CampaignsPage() {
  useDocumentTitle('Campaigns');
  const { user } = useAuth();
  const navigate = useNavigate();
  const list = useCampaigns();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader
        title="Campaigns"
        intro="Lists of leads, who calls them, when, and with which script."
        actions={
          can(user!.role, 'campaigns.manage') && (
            <Button onClick={() => setAdding(true)}>
              <Icon name="plus" className="h-4 w-4" /> New campaign
            </Button>
          )
        }
      />
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the campaigns.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <EmptyState title="No campaign yet">A supervisor makes campaigns and adds people to them.</EmptyState>
      )}
      <ul className="grid gap-4 md:grid-cols-2" aria-label="Campaigns">
        {list.data?.results.map((c) => (
          <li key={c.id} className="glass flex flex-col gap-3 rounded-xl2 p-5">
            <div className="flex flex-wrap items-center gap-2">
              <Link to={`/campaigns/${c.id}`} className="font-display text-lg font-semibold text-primary-strong underline">
                {c.name}
              </Link>
              <Badge tone={c.active ? 'success' : 'neutral'}>{c.active ? 'Running' : 'Switched off'}</Badge>
            </div>
            <ProgressBar name={c.name} progress={c.progress} />
            <p className="text-sm text-ink-soft">
              {c.window_start} to {c.window_end}. {c.reps.length ? c.reps.map((r) => r.name).join(', ') : 'Nobody calls yet'}.
            </p>
          </li>
        ))}
      </ul>
      {adding && <CampaignDialog onClose={() => setAdding(false)} onDone={(c) => navigate(`/campaigns/${c.id}`)} />}
    </>
  );
}
