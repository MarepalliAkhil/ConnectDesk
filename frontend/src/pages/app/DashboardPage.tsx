import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { AvailabilityToggle } from '@/components/AvailabilityToggle';
import { CallHome } from '@/components/CallHome';
import { ChartCard } from '@/components/ChartCard';
import { DemoDataBox } from '@/components/DemoDataBox';
import { DeskHome } from '@/components/DeskHome';
import { ErrorNote, PageHeader, StatTile } from '@/components/ui';
import { api } from '@/lib/api';
import { firstName } from '@/lib/format';
import { useDocumentTitle, useMediaQuery } from '@/lib/hooks';
import type { ChartData, Tile } from '@/lib/types';

/** The desk (DeskHome), then the tiles and charts of every module that has a backend/<module>/dashboard.py. */
export function DashboardPage() {
  useDocumentTitle('Dashboard');
  const { user } = useAuth();
  // On wider screens it is in the top bar.
  const isPhone = !useMediaQuery('(min-width: 768px)');
  const data = useQuery({ queryKey: ['dashboard'], queryFn: () => api<{ tiles: Tile[]; charts: ChartData[] }>('/dashboard') });
  return (
    <>
      <PageHeader
        title={`Hello, ${firstName(user!.full_name)}`}
        intro={`${user!.org.name}, today.`}
        actions={isPhone && <AvailabilityToggle />}
      />
      {user!.is_platform_admin && <DemoDataBox />}
      <CallHome />
      <DeskHome />
      {data.isError && <ErrorNote onRetry={() => void data.refetch()}>We could not load the dashboard.</ErrorNote>}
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
