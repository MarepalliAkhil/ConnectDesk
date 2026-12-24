import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '@/lib/api';
import { PRIORITIES } from '@/lib/desk';
import { formatTime } from '@/lib/format';
import type { Home } from '@/lib/types';
import { ChartCard } from './ChartCard';
import { SlaBadge } from './Sla';
import { Badge, Card, ErrorNote, PageLoader, StatTile } from './ui';

/** The top of the dashboard: an agent's own work, and for supervisors the state of the whole desk. */
export function DeskHome() {
  const home = useQuery({ queryKey: ['home'], queryFn: () => api<Home>('/desk/home'), refetchInterval: 60_000 });
  if (home.isPending) return <PageLoader />;
  if (home.isError) return <ErrorNote onRetry={() => void home.refetch()}>We could not load your desk.</ErrorNote>;
  const { tiles, charts, lists, no_team } = home.data;
  return (
    <div className="mb-6 flex flex-col gap-6">
      {no_team && (
        <p role="status" className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          You are not in a team yet, so no tickets are shown. An admin can add you under Desk settings.
        </p>
      )}
      <ul className="grid grid-cols-2 gap-4 lg:grid-cols-3" aria-label="Numbers">
        {tiles.map((t) => (
          <li key={t.key}>
            {t.link ? (
              <Link to={t.link} className="lift block h-full rounded-xl2">
                <StatTile label={t.label} value={t.value} />
              </Link>
            ) : (
              <StatTile label={t.label} value={t.value} />
            )}
          </li>
        ))}
      </ul>
      <div className="lg:columns-2 lg:gap-6">
        {lists.map((list) => (
          <div key={list.key} className="mb-6 break-inside-avoid">
            <Card>
              <h2 className="font-display text-lg font-semibold text-ink">{list.title}</h2>
              {list.items.length === 0 && <p className="mt-3 text-sm text-muted">{list.empty}</p>}
              <ul className="mt-2 divide-y divide-ink/10">
                {list.items.map((item) => (
                  <li key={item.id}>
                    <Link to={item.link} className="block rounded-lg px-1 py-3 hover:bg-primary-soft">
                      <span className="block break-words font-semibold text-ink">{item.title}</span>
                      <span className="mt-0.5 line-clamp-1 block text-sm text-ink-soft">{item.text}</span>
                      <span className="mt-1.5 flex flex-wrap gap-2">
                        {item.sla && <SlaBadge sla={item.sla} since={home.dataUpdatedAt} />}
                        {(item.priority === 'high' || item.priority === 'urgent') && (
                          <Badge tone={PRIORITIES[item.priority].tone}>{PRIORITIES[item.priority].label}</Badge>
                        )}
                        {item.at && <span className="text-xs text-muted">since {formatTime(item.at)}</span>}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        ))}
        {charts.map((c) => (
          <div key={c.key} className="mb-6 break-inside-avoid">
            <ChartCard chart={c} />
          </div>
        ))}
      </div>
    </div>
  );
}
