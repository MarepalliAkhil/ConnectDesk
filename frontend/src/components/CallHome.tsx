import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '@/lib/api';
import { clock, STATES, type PhoneHome } from '@/lib/calls';
import { percentText, type SalesHome } from '@/lib/sales';
import { Icon } from './Icon';
import { FollowUpList } from './sales/FollowUps';
import { Leaderboard } from './sales/Leaderboard';
import { ProgressBar } from './sales/ProgressBar';
import { Button, Card, ErrorNote, StatTile } from './ui';

function Tiles({ label, tiles }: { label: string; tiles: { label: string; value: string | number; link: string }[] }) {
  return (
    <ul className="grid grid-cols-2 gap-4 lg:grid-cols-3" aria-label={label}>
      {tiles.map((t) => (
        <li key={t.label}>
          <Link to={t.link} className="lift block h-full rounded-xl2">
            <StatTile label={t.label} value={t.value} />
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** What the call centre and sales calling add to the dashboard, by role. */
export function CallHome() {
  const navigate = useNavigate();
  const phone = useQuery({ queryKey: ['phone-home'], queryFn: () => api<PhoneHome>('/phone/home'), refetchInterval: 60_000 });
  const sales = useQuery({ queryKey: ['sales-home'], queryFn: () => api<SalesHome>('/sales/home'), refetchInterval: 60_000 });
  const failed = [phone, sales].filter((q) => q.isError);
  const board = phone.data?.wallboard;
  const rep = sales.data?.rep;
  const leaders = sales.data?.leaderboard;
  return (
    <div className="mb-6 flex flex-col gap-6 empty:hidden">
      {failed.length > 0 && <ErrorNote onRetry={() => failed.forEach((q) => void q.refetch())}>We could not load the calls.</ErrorNote>}
      {rep && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display text-lg font-semibold text-ink">Today’s follow-ups</h2>
              <p className="text-sm text-ink-soft">
                {rep.follow_ups_total} due today{rep.overdue > 0 && <strong className="text-danger">, {rep.overdue} overdue</strong>}. My
                conversion rate: {percentText(rep.conversion_percent)} of the people I reached, last 8 weeks.
              </p>
            </div>
            <Button onClick={() => navigate('/calling')}>
              <Icon name="phone" className="h-4 w-4" /> Start calling
            </Button>
          </div>
          <FollowUpList compact rows={rep.follow_ups} />
          {rep.campaigns.length > 0 && (
            <ul className="mt-4 grid gap-4 border-t border-ink/10 pt-4 md:grid-cols-2" aria-label="My campaigns">
              {rep.campaigns.map((c) => (
                <li key={c.id}>
                  <Link to={`/campaigns/${c.id}`} className="font-semibold text-primary-strong underline">
                    {c.name}
                  </Link>
                  <ProgressBar name={c.name} progress={c} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      {phone.data?.me && !board && (
        <Tiles
          label="My calls"
          tiles={[
            { label: 'My state', value: STATES[phone.data.me.state].label, link: '/calls' },
            { label: 'Calls handled today', value: phone.data.me.handled, link: '/calls?agent=me' },
            {
              label: phone.data.callbacks.late ? `Callbacks due, ${phone.data.callbacks.late} late` : 'Callbacks due',
              value: phone.data.callbacks.open,
              link: '/calls?tab=callbacks',
            },
          ]}
        />
      )}
      {board && (
        <Tiles
          label="Call centre now"
          tiles={[
            { label: 'Calls waiting', value: board.waiting, link: '/wallboard' },
            { label: 'Longest wait', value: clock(board.longest_wait), link: '/wallboard' },
            {
              label: `Answered within ${board.service_level.seconds} s`,
              value: board.service_level.percent === null ? '–' : `${board.service_level.percent}%`,
              link: '/wallboard',
            },
            { label: 'Abandoned today', value: board.service_level.abandoned, link: '/calls?result=abandoned' },
            { label: 'Calls today', value: board.calls_today, link: '/calls' },
            {
              label: board.callbacks_late ? `Callbacks waiting, ${board.callbacks_late} late` : 'Callbacks waiting',
              value: board.callbacks_open,
              link: '/calls?tab=callbacks',
            },
          ]}
        />
      )}
      {leaders && leaders.length > 0 && (
        <section aria-labelledby="leaders">
          <h2 id="leaders" className="mb-2 font-display text-lg font-semibold text-ink">
            Sales, last 8 weeks
          </h2>
          <Leaderboard caption="Sales leaderboard" rows={leaders} />
        </section>
      )}
    </div>
  );
}
