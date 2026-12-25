import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { CallPanel } from '@/components/calls/CallPanel';
import { SampleTranscript, WrapUpClock } from '@/components/calls/WrapUp';
import { CoachingBox, LeadScore } from '@/components/deskai/Coaching';
import { Icon } from '@/components/Icon';
import { FollowUpList } from '@/components/sales/FollowUps';
import { Bar } from '@/components/sales/ProgressBar';
import { OutcomeForm } from '@/components/sales/OutcomeForm';
import { Badge, Button, Card, ErrorNote, PageHeader, PageLoader, SelectField } from '@/components/ui';
import { useAuth } from '@/auth/AuthContext';
import { api, problemText } from '@/lib/api';
import { usePhone, type Phone } from '@/lib/calls';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { STAGES, useCampaigns, useDialerAction, type Dialer, type FollowUp } from '@/lib/sales';
import type { Paginated } from '@/lib/types';

function StartCard() {
  const { user } = useAuth();
  const campaigns = useCampaigns();
  const [params] = useSearchParams();
  const act = useDialerAction();
  const [chosen, setChosen] = useState(params.get('campaign') ?? '');
  const mine = (campaigns.data?.results ?? []).filter((c) => c.active && c.reps.some((r) => r.id === user!.id));
  const id = mine.some((c) => c.id === chosen) ? chosen : (mine[0]?.id ?? '');
  const campaign = mine.find((c) => c.id === id);
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Power dialer</h2>
      <p className="mt-1 text-sm text-muted">
        Calls the leads of a campaign one after the other. The calls are simulated: nobody’s phone rings, and some of them are not answered,
        as in real life.
      </p>
      {campaigns.isPending && <PageLoader />}
      {campaigns.isError && <ErrorNote onRetry={() => void campaigns.refetch()}>We could not load the campaigns.</ErrorNote>}
      {act.isError && (
        <div className="mt-3">
          <ErrorNote>{problemText(act.error)}</ErrorNote>
        </div>
      )}
      {campaigns.data && !mine.length && (
        <p className="mt-4 text-sm text-ink-soft">You are in no running campaign. A supervisor adds people to campaigns.</p>
      )}
      {campaign && (
        <div className="mt-4 flex flex-col gap-4">
          <SelectField
            label="Campaign"
            hint={`${campaign.progress.waiting} leads waiting. Calls from ${campaign.window_start} to ${campaign.window_end} in each lead’s own time zone.`}
            value={id}
            onChange={(e) => setChosen(e.target.value)}
          >
            {mine.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectField>
          <Button className="self-start" disabled={act.isPending} onClick={() => act.mutate({ path: '/dialer', body: { campaign: id } })}>
            <Icon name="phone" className="h-4 w-4" /> Start calling
          </Button>
        </div>
      )}
    </Card>
  );
}

function Skipped({ rows }: { rows: NonNullable<Dialer['session']>['skipped'] }) {
  if (!rows.length) return null;
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Skipped, and why</h2>
      <ul className="mt-2 divide-y divide-ink/10 text-sm" aria-label="Skipped leads">
        {rows.map((s, i) => (
          <li key={`${s.lead}-${i}`} className="py-2">
            <Link to={`/leads/${s.lead}`} className="font-semibold text-primary-strong underline">
              {s.name}
            </Link>
            <span className="block text-ink-soft">{s.reason}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** The lead on the line, the script, the call and then its outcome. */
function CurrentLead({ dialer, phone, since }: { dialer: Dialer; phone: Phone | undefined; since: number }) {
  const { lead, script, campaign, ended, id } = dialer.attempt!;
  const live = phone?.call?.attempt === id ? phone.call : null;
  const last = phone?.to_wrap_up?.attempt === id ? phone.to_wrap_up : null;
  const [savedFor, setSavedFor] = useState('');
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-xl font-semibold text-ink">
          <Link to={`/leads/${lead.id}`} className="underline">
            {lead.name}
          </Link>
        </h2>
        <Badge tone={STAGES[lead.stage].tone}>{lead.stage_label}</Badge>
        <LeadScore score={lead.score} />
        {campaign && <span className="text-sm text-muted">{campaign}</span>}
      </div>
      <p className="text-sm text-ink-soft">{[lead.company, lead.source, lead.time_zone].filter(Boolean).join(' · ')}</p>
      <p className="text-xs text-muted">Consent: {lead.consent_source || 'none recorded'}</p>
      {lead.notes && <p className="mt-2 whitespace-pre-line break-words text-sm text-ink-soft">{lead.notes}</p>}
      {lead.score_reasons.length > 0 && (
        <p className="mt-2 text-xs text-muted">Score: {lead.score_reasons.map((r) => r.text).join(' · ')}</p>
      )}
      <div className="mt-4 grid gap-5 md:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-medium text-ink">Script</h3>
          <p className="whitespace-pre-line break-words rounded-xl bg-canvas-deep px-4 py-3 text-sm leading-relaxed text-ink">
            {script || 'No script for this call.'}
          </p>
        </div>
        <div className="flex flex-col gap-4">
          {live && !ended && <CallPanel key={live.id} phone={phone!} since={since} />}
          {!live && !ended && <p className="text-sm text-muted">Connecting…</p>}
          {ended && (
            <>
              <OutcomeForm key={id} attempt={id} onSaved={() => setSavedFor(id)} />
              {savedFor === id && <CoachingBox attempt={id} />}
              {phone && <WrapUpClock phone={phone} since={since} />}
              {last && <SampleTranscript lines={last.sample_transcript} />}
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

function Session({ dialer, phone }: { dialer: Dialer; phone: Phone | undefined }) {
  const session = dialer.session!;
  const act = useDialerAction();
  const running = session.state === 'running';
  const idle = !dialer.attempt && !phone?.call;
  const wrapping = phone?.state === 'wrap_up';
  // The outcome is saved and the wrap-up is over: the next lead, by itself. Once per pause between calls.
  const asked = useRef(false);
  const { mutate, isPending, isError } = act;
  const ready = running && idle && !wrapping && phone !== undefined;
  useEffect(() => {
    if (!ready) {
      asked.current = false;
      return;
    }
    if (asked.current || isPending) return;
    asked.current = true;
    const timer = setTimeout(() => mutate({ path: '/dialer/next' }), 600);
    return () => {
      clearTimeout(timer);
      asked.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- isPending must not cancel the timer it started
  }, [ready, mutate]);
  const set = (state: string) => act.mutate({ path: '/dialer', method: 'PATCH', body: { state } });
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-lg font-semibold text-ink">{session.campaign.name}</h2>
        <Badge tone={running ? 'success' : 'warning'}>{running ? 'Calling' : 'Paused'}</Badge>
      </div>
      <p className="mt-1 text-sm text-ink-soft" role="status">
        {session.done} of {session.total} leads finished, {session.waiting} can be called now.
        {running && idle && !wrapping && !isError && ' Looking for the next lead…'}
      </p>
      <Bar label="Finished leads" value={session.done} max={session.total} />
      {act.isError && (
        <div className="mt-3">
          <ErrorNote>{problemText(act.error)}</ErrorNote>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {running && idle && (wrapping || isError) && (
          <Button disabled={isPending} onClick={() => act.mutate({ path: '/dialer/next', body: { now: true } })}>
            Next lead now
          </Button>
        )}
        {running ? (
          <Button variant="secondary" disabled={isPending} onClick={() => set('paused')}>
            Pause
          </Button>
        ) : (
          <Button disabled={isPending} onClick={() => set('running')}>
            Resume
          </Button>
        )}
        <Button variant="ghost" disabled={isPending} onClick={() => set('ended')}>
          Stop calling
        </Button>
      </div>
    </Card>
  );
}

function Today() {
  const list = useQuery({
    queryKey: ['follow-ups', 'today'],
    queryFn: () => api<Paginated<FollowUp>>('/follow-ups?when=today&rep=me&page_size=50'),
    refetchInterval: 60_000,
  });
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Today</h2>
      <p className="text-sm text-muted">The calls you promised, by time and then priority.</p>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load your follow-ups.</ErrorNote>}
      {list.data?.results.length === 0 && <p className="mt-3 text-sm text-ink-soft">Nothing is due today.</p>}
      {list.data && <FollowUpList rows={list.data.results} />}
    </Card>
  );
}

export function CallingPage() {
  useDocumentTitle('Sales calling');
  const navigate = useNavigate();
  const phone = usePhone();
  const busy = Boolean(phone.data?.call) || phone.data?.state === 'wrap_up';
  const dialer = useQuery({ queryKey: ['dialer'], queryFn: () => api<Dialer>('/dialer'), refetchInterval: busy ? 3_000 : 15_000 });
  const d = dialer.data;
  const session = d?.session && d.session.state !== 'ended' ? d.session : null;
  return (
    <>
      <PageHeader
        title="Sales calling"
        intro="Every call here is simulated."
        actions={
          <Button variant="secondary" onClick={() => navigate('/leads')}>
            All leads
          </Button>
        }
      />
      {dialer.isPending && <PageLoader />}
      {dialer.isError && <ErrorNote onRetry={() => void dialer.refetch()}>We could not load the dialer.</ErrorNote>}
      {d && (
        <div className="flex flex-col gap-6">
          {d.session?.state === 'ended' && !d.attempt && d.session.waiting === 0 && (
            <p role="status" className="rounded-xl bg-success-soft px-4 py-3 text-sm text-success">
              Nobody is left to call in {d.session.campaign.name} now.
              {d.next_at && ` The next lead may be called ${formatTime(d.next_at)}.`}
            </p>
          )}
          {d.attempt && <CurrentLead dialer={d} phone={phone.data} since={phone.dataUpdatedAt} />}
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <div className="flex min-w-0 flex-col gap-6">
              {session ? <Session dialer={d} phone={phone.data} /> : !d.attempt && <StartCard />}
              {d.session && <Skipped rows={d.session.skipped} />}
            </div>
            <Today />
          </div>
        </div>
      )}
    </>
  );
}
