import { useQuery } from '@tanstack/react-query';
import { ChartCard } from '@/components/ChartCard';
import { Leaderboard } from '@/components/sales/Leaderboard';
import { DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, SelectField } from '@/components/ui';
import { useAuth } from '@/auth/AuthContext';
import { api, qs } from '@/lib/api';
import { useFilters } from '@/lib/desk';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { percentText, useCampaigns, type Performance } from '@/lib/sales';
import { duration } from '@/lib/sla';

const dayFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const day = (iso: string) => dayFmt.format(new Date(`${iso}T00:00:00Z`));

export function PerformancePage() {
  useDocumentTitle('Performance');
  const { user } = useAuth();
  const { get, set } = useFilters();
  const everyone = user!.role !== 'sales_rep' && can(user!.role, 'sales.performance');
  const people = useCampaigns(everyone).data?.people ?? [];
  const period = get('period') === 'week' ? 'week' : 'day';
  const rep = everyone ? get('rep') : '';
  const data = useQuery({
    queryKey: ['performance', period, rep],
    queryFn: () => api<Performance>(`/sales/performance${qs({ period, rep })}`),
    placeholderData: (previous) => previous,
  });
  const p = data.data;
  const head = p?.period === 'week' ? 'Week from' : 'Day';
  return (
    <>
      <PageHeader title="Performance" intro={everyone ? 'What every sales rep did.' : 'Your own numbers. Other reps cannot see them.'} />
      <div className="mb-5 grid max-w-xl gap-3 sm:grid-cols-2">
        <SelectField label="Period" value={period} onChange={(e) => set({ period: e.target.value === 'week' ? 'week' : '' })}>
          <option value="day">By day, last 14 days</option>
          <option value="week">By week, last 8 weeks</option>
        </SelectField>
        {everyone && (
          <SelectField label="Rep" value={rep} onChange={(e) => set({ rep: e.target.value })}>
            <option value="">Everybody</option>
            {people.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>
      {data.isPending && <PageLoader />}
      {data.isError && <ErrorNote onRetry={() => void data.refetch()}>We could not load the numbers.</ErrorNote>}
      {p && !p.reps.length && <EmptyState title="No sales calls in this time" />}
      {p && p.reps.length > 0 && (
        <div className="flex flex-col gap-6">
          <Leaderboard caption="Reps" rows={p.reps} />
          <div className="grid gap-6 lg:grid-cols-2">
            <ChartCard
              chart={{
                key: 'calls',
                title: 'Calls made',
                x_label: head,
                y_label: 'Calls',
                points: p.periods.map((row) => ({ x: day(row.start), y: row.calls })),
              }}
            />
            <ChartCard
              chart={{
                key: 'conversions',
                title: 'Conversions',
                x_label: head,
                y_label: 'Conversions',
                points: p.periods.map((row) => ({ x: day(row.start), y: row.conversions })),
              }}
            />
          </div>
          <DataTable
            caption={p.period === 'week' ? 'By week' : 'By day'}
            rows={[...p.periods].reverse().map((row) => ({ ...row, id: row.start }))}
            columns={[
              { label: head, className: 'whitespace-nowrap', cell: (r) => day(r.start) },
              { label: 'Calls', className: 'tabular-nums', cell: (r) => r.calls },
              { label: 'Connected', className: 'tabular-nums', cell: (r) => percentText(r.connected_percent) },
              { label: 'Talk time', className: 'tabular-nums', cell: (r) => duration(r.talk_seconds) },
              { label: 'Follow-ups on time', className: 'tabular-nums', cell: (r) => percentText(r.on_time_percent) },
              { label: 'Conversions', className: 'tabular-nums', cell: (r) => r.conversions },
            ]}
          />
        </div>
      )}
    </>
  );
}
