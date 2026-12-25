import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { CoachingBox, ScoreReasons } from '@/components/deskai/Coaching';
import { Icon } from '@/components/Icon';
import { FollowUpDialog, FollowUpList } from '@/components/sales/FollowUps';
import { LeadDialog } from '@/components/sales/LeadForms';
import { Badge, Button, Card, Chip, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api, problemText } from '@/lib/api';
import { clock } from '@/lib/calls';
import { formatDate, formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { refreshSales, STAGES, useDialerAction, type LeadDetail } from '@/lib/sales';

export function LeadPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<'edit' | 'follow-up' | null>(null);
  const [coached, setCoached] = useState('');
  const lead = useQuery({ queryKey: ['lead', id], queryFn: () => api<LeadDetail>(`/leads/${id}`) });
  const call = useDialerAction();
  // By lead, not by number: a rep who sees only the last digits can block it too.
  const block = useMutation({
    mutationFn: () => api('/dnc', { method: 'POST', body: { lead: id, reason: 'Asked not to be called' } }),
    onSuccess: () => refreshSales(client),
  });
  const l = lead.data;
  useDocumentTitle(l?.name);
  if (lead.isPending) return <PageLoader />;
  if (!l) return <ErrorNote onRetry={() => void lead.refetch()}>We could not open this lead.</ErrorNote>;
  const may = (action: string) => can(user!.role, action);
  const open = l.follow_ups.filter((f) => f.status === 'open');
  const facts: [string, string][] = [
    ['Phone', l.phone],
    ['Email', l.email],
    ['Company', l.company],
    ['Source', l.source],
    ['Consent', [l.consent_source, l.consent_at && formatDate(l.consent_at)].filter(Boolean).join(', ')],
    ['Time zone', l.time_zone],
    ['Owner', l.owner?.name ?? ''],
  ];
  const failed = call.isError ? call.error : block.isError ? block.error : null;
  return (
    <>
      <Link to="/leads" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Leads
      </Link>
      <PageHeader
        title={l.name}
        intro={<Badge tone={STAGES[l.stage].tone}>{l.stage_label}</Badge>}
        actions={
          <>
            {may('dialer.use') && (
              <Button
                disabled={call.isPending || Boolean(l.not_callable)}
                onClick={() => call.mutate({ path: `/leads/${l.id}/call` }, { onSuccess: () => navigate('/calling') })}
              >
                <Icon name="phone" className="h-4 w-4" /> Call
              </Button>
            )}
            {may('follow_ups.update') && (
              <Button variant="secondary" onClick={() => setDialog('follow-up')}>
                Plan follow-up
              </Button>
            )}
            {may('leads.update') && (
              <Button variant="secondary" onClick={() => setDialog('edit')}>
                Edit
              </Button>
            )}
          </>
        }
      />
      {failed && (
        <div className="mb-4">
          <ErrorNote>{problemText(failed)}</ErrorNote>
        </div>
      )}
      {l.not_callable && (
        <p className="mb-5 rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">This lead cannot be called now. {l.not_callable}.</p>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Details</h2>
          <dl className="mt-3 flex flex-col gap-3 text-sm">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted">{label}</dt>
                <dd className="break-words font-medium text-ink">{value || (label === 'Consent' ? 'None recorded' : 'Not known')}</dd>
              </div>
            ))}
          </dl>
          {l.tags.length > 0 && (
            <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="Tags">
              {l.tags.map((t) => (
                <li key={t}>
                  <Chip>{t}</Chip>
                </li>
              ))}
            </ul>
          )}
          {l.notes && <p className="mt-4 whitespace-pre-line break-words text-sm text-ink-soft">{l.notes}</p>}
          <div className="mt-4 border-t border-ink/10 pt-4">
            <ScoreReasons score={l.score} reasons={l.score_reasons} />
          </div>
          <div className="mt-4 flex flex-col items-start gap-1 text-sm font-semibold">
            {l.contact && (
              <Link to={`/contacts/${l.contact}`} className="text-primary-strong underline">
                Open the customer
              </Link>
            )}
            {may('dnc.add') && l.phone && !l.not_callable.includes('do-not-call') && (
              <button type="button" className="min-h-10 text-danger underline" disabled={block.isPending} onClick={() => block.mutate()}>
                Never call this number
              </button>
            )}
          </div>
        </Card>
        <div className="flex min-w-0 flex-col gap-6">
          {open.length > 0 && (
            <Card>
              <h2 className="font-display text-lg font-semibold text-ink">Planned calls</h2>
              <FollowUpList rows={open} />
            </Card>
          )}
          <Card>
            <h2 className="font-display text-lg font-semibold text-ink">Calls</h2>
            {!l.attempts.length && <p className="mt-3 text-sm text-muted">Nobody has called yet.</p>}
            <ol className="mt-2 divide-y divide-ink/10" aria-label="Calls to this lead">
              {l.attempts.map((a) => (
                <li key={a.id} className="py-3 text-sm">
                  <span className="font-semibold text-ink">{a.outcome_label || 'No outcome yet'}</span>
                  <span className="block text-ink-soft">
                    {[formatTime(a.at), a.rep, a.campaign, a.talk_seconds ? clock(a.talk_seconds) : ''].filter(Boolean).join(' · ')}
                  </span>
                  {a.notes && <span className="block whitespace-pre-line break-words text-ink-soft">{a.notes}</span>}
                  {a.outcome && a.talk_seconds > 0 && may('coaching.read') && (
                    <button
                      type="button"
                      aria-expanded={coached === a.id}
                      className="mt-1 min-h-10 font-semibold text-primary-strong underline"
                      onClick={() => setCoached(coached === a.id ? '' : a.id)}
                    >
                      {coached === a.id ? 'Hide coaching' : 'Objections and follow-up'}
                    </button>
                  )}
                  {coached === a.id && <CoachingBox attempt={a.id} />}
                </li>
              ))}
            </ol>
          </Card>
        </div>
      </div>
      {dialog === 'edit' && <LeadDialog lead={l} onClose={() => setDialog(null)} onDone={() => setDialog(null)} />}
      {dialog === 'follow-up' && <FollowUpDialog lead={l.id} onClose={() => setDialog(null)} />}
    </>
  );
}
