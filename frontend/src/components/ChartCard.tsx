import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useStill } from '@/lib/appearance';
import type { ChartData } from '@/lib/types';
import { WhenVisible } from './motion';
import { Card } from './ui';

const axis = { fill: 'rgb(var(--c-muted))', fontSize: 12 };

/** One series as columns, with the same numbers as a table underneath (for everyone, not only screen readers). */
export function ChartCard({ chart }: { chart: ChartData }) {
  const still = useStill();
  const empty = chart.points.every((p) => p.y === 0);
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">{chart.title}</h2>
      {empty ? (
        <p className="mt-3 text-muted">Nothing to show yet.</p>
      ) : (
        <>
          <WhenVisible className="mt-4 h-64">
            <div aria-hidden="true" className="h-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart.points} margin={{ top: 8, right: 8, bottom: 0, left: -20 }} accessibilityLayer={false}>
                  <CartesianGrid vertical={false} stroke="rgb(var(--c-ink) / 0.1)" />
                  <XAxis dataKey="x" tick={axis} tickLine={false} axisLine={{ stroke: 'rgb(var(--c-ink) / 0.25)' }} />
                  <YAxis allowDecimals={false} tick={axis} tickLine={false} axisLine={false} />
                  <Tooltip
                    cursor={{ fill: 'rgb(var(--c-ink) / 0.06)' }}
                    contentStyle={{
                      background: 'rgb(var(--c-surface))',
                      border: '1px solid rgb(var(--c-ink) / 0.15)',
                      borderRadius: 12,
                      color: 'rgb(var(--c-ink))',
                    }}
                    itemStyle={{ color: 'rgb(var(--c-ink))' }}
                  />
                  <Bar
                    dataKey="y"
                    name={chart.y_label}
                    fill="rgb(var(--c-primary))"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={36}
                    isAnimationActive={!still}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </WhenVisible>
          <details className="mt-3">
            <summary className="cursor-pointer text-sm font-semibold text-primary-strong">Show as a table</summary>
            <table className="mt-2 w-full max-w-sm text-left text-sm">
              <caption className="sr-only">{chart.title}</caption>
              <thead>
                <tr>
                  <th scope="col" className="px-3 py-1.5 font-medium text-muted">
                    {chart.x_label}
                  </th>
                  <th scope="col" className="px-3 py-1.5 text-right font-medium text-muted">
                    {chart.y_label}
                  </th>
                </tr>
              </thead>
              <tbody>
                {chart.points.map((p) => (
                  <tr key={p.x}>
                    <td className="px-3 py-1.5 text-ink-soft">{p.x}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums text-ink">{p.y}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </Card>
  );
}
