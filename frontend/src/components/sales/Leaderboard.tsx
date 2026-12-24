import { DataTable } from '@/components/ui';
import { duration } from '@/lib/sla';
import { percentText, type Numbers } from '@/lib/sales';
import type { Ref } from '@/lib/types';

/** One line per rep, the most conversions first. */
export function Leaderboard({ rows, caption }: { rows: (Numbers & Ref)[]; caption: string }) {
  const number = 'tabular-nums';
  return (
    <DataTable
      caption={caption}
      rows={rows}
      columns={[
        { label: 'Name', cell: (r) => <span className="font-semibold text-ink">{r.name}</span> },
        { label: 'Calls', className: number, cell: (r) => r.calls },
        { label: 'Connected', className: number, cell: (r) => percentText(r.connected_percent) },
        { label: 'Talk time', className: `${number} whitespace-nowrap`, cell: (r) => duration(r.talk_seconds) },
        { label: 'Follow-ups on time', className: number, cell: (r) => percentText(r.on_time_percent) },
        { label: 'Conversions', className: number, cell: (r) => `${r.conversions} (${percentText(r.conversion_percent)})` },
      ]}
    />
  );
}
