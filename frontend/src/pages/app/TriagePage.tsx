import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { TriageBody } from '@/components/deskai/TriageCard';
import { GoldenRules } from '@/components/deskai/GoldenRules';
import { CheckboxField, EmptyState, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { CHANNELS } from '@/lib/desk';
import type { TriageQueue } from '@/lib/deskai';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { Channel } from '@/lib/types';

/** New conversations whose triage the server was unsure about, waiting for a person. */
export function TriagePage() {
  useDocumentTitle('Triage');
  const [all, setAll] = useState(false);
  const queue = useQuery({
    queryKey: ['desk-ai', 'triage-queue', all],
    queryFn: () => api<TriageQueue>(`/triage${all ? '?all=1' : ''}`),
    refetchInterval: 30_000,
    retry: false,
  });
  const q = queue.data;
  return (
    <>
      <PageHeader
        title="Triage"
        intro={
          q
            ? `Suggestions under ${q.queue_below}% confidence wait here. From ${q.preselect_at}% a suggestion is pre-ticked, and still needs a person to confirm it.`
            : 'Suggested category, priority, team and tags for new conversations.'
        }
      />
      <div className="mb-4 flex flex-col gap-3">
        <GoldenRules compact />
        <CheckboxField
          label="Show every pending suggestion, not only the unsure ones"
          checked={all}
          onChange={(e) => setAll(e.target.checked)}
        />
      </div>
      {queue.isPending && <PageLoader />}
      {queue.isError && (
        <ErrorNote onRetry={() => void queue.refetch()}>We could not load the triage queue. Desk AI triage may be switched off.</ErrorNote>
      )}
      {q && !q.results.length && (
        <EmptyState title="Nothing to triage">Every new conversation was clear enough, or someone already decided.</EmptyState>
      )}
      <ul className="grid gap-4 lg:grid-cols-2" aria-label="Triage queue">
        {q?.results.map((t) => (
          <li key={t.conversation} className="glass rounded-xl2 p-5">
            <h2 className="font-display text-lg font-semibold text-ink">
              <Link to={`/inbox/${t.conversation}`} className="underline">
                {t.subject}
              </Link>
            </h2>
            <p className="mb-3 text-sm text-muted">
              {t.contact} · {CHANNELS[t.channel as Channel]?.label ?? t.channel} · {formatTime(t.created_at)}
            </p>
            <TriageBody triage={t} mayMerge={false} />
          </li>
        ))}
      </ul>
    </>
  );
}
