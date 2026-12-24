import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ChartCard } from '@/components/ChartCard';
import { DemoDataBox } from '@/components/DemoDataBox';
import { EmptyState, ErrorNote, PageHeader, PageLoader, StatTile } from '@/components/ui';
import { api } from '@/lib/api';
import { firstName } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { ChartData, Tile } from '@/lib/types';

/** Tiles and charts of every module that has a backend/<module>/dashboard.py; nothing to add here. */
export function DashboardPage() {
  useDocumentTitle('Dashboard');
  const { user } = useAuth();
  const data = useQuery({ queryKey: ['dashboard'], queryFn: () => api<{ tiles: Tile[]; charts: ChartData[] }>('/dashboard') });
  return (
    <>
      <PageHeader title={`Hello, ${firstName(user!.full_name)}`} intro={`${user!.org.name}, today.`} />
      {user!.is_platform_admin && <DemoDataBox />}
      {data.isPending && <PageLoader />}
      {data.isError && <ErrorNote onRetry={() => void data.refetch()}>We could not load the dashboard.</ErrorNote>}
      {data.data && data.data.tiles.length + data.data.charts.length === 0 && <EmptyState title="Nothing here yet" />}
      {data.data && (
        <div className="flex flex-col gap-6">
          <ul className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {data.data.tiles.map((t) => (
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
          {data.data.charts.map((c) => (
            <ChartCard key={c.key} chart={c} />
          ))}
        </div>
      )}
    </>
  );
}
