import { useAuth } from '@/auth/AuthContext';
import { ApiError } from '@/lib/api';
import { sendFeedback, useCallAssist, type CallAssist } from '@/lib/deskai';
import { can } from '@/lib/policy';
import { Icon } from '../Icon';
import { Badge, Button } from '../ui';
import { Bullets, MoodLine } from './AssistPanel';

function useAllowedCallAssist(call: string, live: boolean) {
  const { user } = useAuth();
  const allowed = can(user!.role, 'deskai.assist');
  const query = useCallAssist(call, allowed, live);
  const off = query.error instanceof ApiError && query.error.status === 404;
  return allowed && !off ? query : null;
}

/** During a call: what has been said so far, from the simulated transcript, refreshed every few seconds. */
export function CallAssistBox({ call }: { call: string }) {
  const query = useAllowedCallAssist(call, true);
  const data = query?.data;
  if (!data) return null;
  return (
    <section
      aria-label="Desk AI during the call"
      className="flex flex-col gap-2 rounded-xl border border-primary/30 bg-primary-soft/40 px-3 py-3"
    >
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
        <Icon name="sparkle" className="h-4 w-4 text-primary-strong" /> Running summary
      </h3>
      <p className="text-xs text-muted">{data.label}</p>
      {data.running.length ? (
        <ul className="flex flex-col gap-1 text-sm text-ink-soft" aria-label="Running summary">
          {data.running.map((line) => (
            <li key={line} className="break-words">
              {line}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">Nothing said yet.</p>
      )}
      <MoodLine sentiment={data.sentiment} />
      {data.customer && <Bullets bullets={data.customer.bullets.slice(0, 3)} label="Caller summary" />}
    </section>
  );
}

/** After a call: the suggested disposition and note. "Use" fills the form, which the agent can still edit. */
export function WrapUpSuggestion({
  call,
  known,
  onUse,
}: {
  call: string;
  known: (disposition: string) => boolean;
  onUse: (s: CallAssist['wrap_up']) => void;
}) {
  const query = useAllowedCallAssist(call, false);
  const s = query?.data?.wrap_up;
  if (!s || !known(s.disposition)) return null;
  return (
    <div
      className="flex flex-col gap-2 rounded-xl border border-primary/30 bg-primary-soft/40 px-3 py-3 text-sm"
      role="group"
      aria-label="Suggested wrap-up"
    >
      <p className="flex flex-wrap items-center gap-2">
        <Icon name="sparkle" className="h-4 w-4 text-primary-strong" />
        <span className="font-semibold text-ink">Suggested: {s.disposition_label}</span>
        <Badge tone="info">Suggestion</Badge>
      </p>
      <p className="whitespace-pre-line break-words text-ink-soft">{s.notes}</p>
      <p className="text-xs text-muted">{s.reason} Check it before you save.</p>
      <Button
        variant="secondary"
        className="self-start"
        onClick={() => {
          onUse(s);
          void sendFeedback(s.suggestion, true);
        }}
      >
        Use suggestion
      </Button>
    </div>
  );
}
