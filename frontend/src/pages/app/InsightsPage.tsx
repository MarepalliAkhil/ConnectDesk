import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ChartCard } from '@/components/ChartCard';
import { GoldenRules } from '@/components/deskai/GoldenRules';
import { Icon } from '@/components/Icon';
import { Badge, Card, DataTable, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { FEATURE_NAMES, MOODS, type Insights, type Mood } from '@/lib/deskai';
import { useDocumentTitle } from '@/lib/hooks';

/** /insights: what customers contact us about, what is new today, and how Desk AI is used and what it costs. */
export function InsightsPage() {
  useDocumentTitle('Insights');
  const insights = useQuery({
    queryKey: ['desk-ai', 'insights'],
    queryFn: () => api<Insights>('/insights'),
    refetchInterval: 60_000,
    retry: false,
  });
  const d = insights.data;
  return (
    <>
      <PageHeader
        title="Insights"
        intro="Counted from this week's conversations and Desk AI's own usage log. Nothing here changes anything."
      />
      <div className="mb-5">
        <GoldenRules compact />
      </div>
      {insights.isPending && <PageLoader />}
      {insights.isError && (
        <ErrorNote onRetry={() => void insights.refetch()}>We could not load the insights. They may be switched off.</ErrorNote>
      )}
      {d && (
        <div className="flex flex-col gap-5">
          <Card>
            <h2 className="flex items-center gap-2 font-display text-lg font-semibold text-ink">
              <Icon name="sparkle" className="h-5 w-5 text-primary-strong" /> Emerging today
            </h2>
            {d.emerging.length ? (
              <ul className="mt-2 flex flex-col gap-1.5 text-sm" aria-label="Emerging issues">
                {d.emerging.map((e) => (
                  <li key={e.phrase} className="flex flex-wrap items-center gap-2">
                    <Badge tone="warning">{e.today} today</Badge>
                    <span className="text-ink">{e.text}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-muted">Nothing unusual today.</p>
            )}
            {Object.keys(d.mood).length > 0 && (
              <p className="mt-3 flex flex-wrap items-center gap-2 text-sm text-ink-soft">
                Mood of today's messages:
                {Object.entries(d.mood).map(([mood, n]) => (
                  <Badge key={mood} tone={MOODS[mood as Mood]?.tone ?? 'neutral'}>
                    {MOODS[mood as Mood]?.label ?? mood}: {n}
                  </Badge>
                ))}
              </p>
            )}
          </Card>
          <ChartCard
            chart={{
              key: 'volume',
              title: 'New conversations per day, last 14 days',
              x_label: 'Day',
              y_label: 'Conversations',
              points: d.volume.map((v) => ({ x: v.day.slice(5), y: v.count })),
            }}
          />
          <h2 className="-mb-3 font-display text-lg font-semibold text-ink">Top issues: this week against the week before</h2>
          <DataTable
            caption="Contact reasons: this week against the week before"
            rows={d.reasons.map((r) => ({ ...r, id: r.key }))}
            columns={[
              { label: 'Reason', cell: (r) => r.label },
              { label: 'Last 7 days', className: 'tabular-nums', cell: (r) => r.count },
              { label: 'The 7 days before', className: 'tabular-nums', cell: (r) => r.previous },
              {
                label: 'Trend',
                cell: (r) =>
                  r.count > r.previous ? (
                    <Badge tone="warning">Up {r.count - r.previous}</Badge>
                  ) : r.count < r.previous ? (
                    <Badge tone="success">Down {r.previous - r.count}</Badge>
                  ) : (
                    <Badge>Same</Badge>
                  ),
              },
            ]}
          />
          <div className="grid gap-5 lg:grid-cols-2">
            <ChartCard
              chart={{
                key: 'reasons',
                title: 'Top contact reasons, last 7 days',
                x_label: 'Reason',
                y_label: 'Conversations',
                points: d.reasons.map((r) => ({ x: r.label, y: r.count })),
              }}
            />
            <ChartCard
              chart={{
                key: 'cost',
                title: `AI cost per day${d.currency ? ` (${d.currency})` : ''}`,
                x_label: 'Day',
                y_label: 'Cost',
                points: d.cost.map((c) => ({ x: c.day.slice(5), y: Number(c.cost) })),
              }}
            />
          </div>
          <Card>
            <h2 className="font-display text-lg font-semibold text-ink">Deflection opportunities</h2>
            <p className="mt-1 text-sm text-muted">Questions an article answers, and topics that have none yet.</p>
            {d.deflection.length ? (
              <ul className="mt-2 flex flex-col gap-1.5 text-sm" aria-label="Deflection opportunities">
                {d.deflection.map((x) => (
                  <li key={`${x.kind}-${x.title}`} className="text-ink-soft">
                    {x.kind === 'article' && x.article ? (
                      <Link to={`/kb/${x.article}`} className="font-semibold text-primary-strong underline">
                        {x.text}
                      </Link>
                    ) : (
                      <span>
                        <Badge tone="info">Write one</Badge> {x.text}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-muted">No pattern this week.</p>
            )}
          </Card>
          <h2 className="-mb-3 font-display text-lg font-semibold text-ink">How often suggestions are used</h2>
          <DataTable
            caption="AI suggestion acceptance rate per feature"
            rows={d.acceptance.map((a) => ({ ...a, id: a.feature }))}
            columns={[
              { label: 'Feature', cell: (a) => FEATURE_NAMES[a.feature] ?? a.feature },
              { label: 'Shown', className: 'tabular-nums', cell: (a) => a.shown },
              { label: 'Accepted', className: 'tabular-nums', cell: (a) => a.accepted },
              { label: 'Rate', className: 'tabular-nums', cell: (a) => (a.percent == null ? '-' : `${a.percent}%`) },
            ]}
          />
        </div>
      )}
    </>
  );
}
