import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Card,
  CheckboxField,
  DataTable,
  ErrorNote,
  PageHeader,
  PageLoader,
  StatTile,
  SuccessNote,
  TextField,
} from '@/components/ui';
import type { AiSettings, AiUsage } from '@/lib/ai';
import { api, ApiError, errorText } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { assistantName } from '@/lib/product';

type NumberKey =
  | 'per_user_daily_requests'
  | 'org_daily_requests'
  | 'monthly_budget'
  | 'timeout_seconds'
  | 'retries'
  | 'breaker_failures'
  | 'breaker_cooldown_seconds'
  | 'max_tool_calls'
  | 'max_output_tokens'
  | 'memory_turns';

const NUMBERS: { key: NumberKey; label: string; hint: string }[] = [
  { key: 'per_user_daily_requests', label: 'Questions per person per day', hint: 'Over this, that person gets simple answers.' },
  { key: 'org_daily_requests', label: 'Questions per day, everyone', hint: 'Over this, everyone gets simple answers.' },
  { key: 'monthly_budget', label: 'Monthly budget', hint: 'Reaching it switches AI off until next month.' },
  { key: 'timeout_seconds', label: 'Timeout (seconds)', hint: '2 to 120.' },
  { key: 'retries', label: 'Retries', hint: '0 to 3.' },
  { key: 'breaker_failures', label: 'Failures before pausing', hint: '1 to 50 in a row.' },
  { key: 'breaker_cooldown_seconds', label: 'Pause (seconds)', hint: 'Simple answers meanwhile.' },
  { key: 'max_tool_calls', label: 'Lookups per question', hint: '1 to 8.' },
  { key: 'max_output_tokens', label: 'Longest answer (tokens)', hint: '64 to 4000.' },
  { key: 'memory_turns', label: 'Turns remembered', hint: '0 turns memory off.' },
];

/** Agents are listed in backend/ai/agents.py. */
const AGENTS: Record<string, string> = { workspace: 'Everyday work', admin: 'Its own usage and cost (administrators)' };

function SettingsForm({ initial }: { initial: AiSettings }) {
  const client = useQueryClient();
  const [form, setForm] = useState(initial);
  useEffect(() => setForm(initial), [initial]);
  const save = useMutation({
    mutationFn: (body: Partial<AiSettings>) => api<AiSettings>('/ai/settings', { method: 'PUT', body }),
    onSuccess: (data) => {
      client.setQueryData(['ai-settings'], data);
      void client.invalidateQueries({ queryKey: ['ai-status'] });
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    const numbers = Object.fromEntries(NUMBERS.map(({ key }) => [key, form[key]]));
    save.mutate({ enabled: form.enabled, agents: form.agents, ...numbers });
  };
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Switches</h2>
        <CheckboxField
          label={`Use the AI service for ${assistantName}`}
          hint="Each person accepts a notice first. When this is off, fails or reaches a limit, it only points to pages."
          checked={form.enabled}
          onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
        />
        <fieldset className="mt-3">
          <legend className="text-sm font-semibold text-ink">What it helps with</legend>
          {Object.keys(form.agents).map((agent) => (
            <CheckboxField
              key={agent}
              label={AGENTS[agent] ?? agent}
              checked={form.agents[agent]}
              onChange={(e) => setForm({ ...form, agents: { ...form.agents, [agent]: e.target.checked } })}
            />
          ))}
        </fieldset>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Limits</h2>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          {NUMBERS.map(({ key, label, hint }) => (
            <TextField
              key={key}
              label={key === 'monthly_budget' ? `${label} (${form.currency})` : label}
              hint={hint}
              inputMode="decimal"
              value={String(form[key])}
              error={errors[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
            />
          ))}
        </div>
      </Card>
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Saved. The change is in the audit log.</SuccessNote>}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        Save settings
      </Button>
    </form>
  );
}

function Usage({ usage, currency }: { usage: AiUsage; currency: string }) {
  return (
    <section aria-labelledby="usage-heading" className="flex flex-col gap-4">
      <h2 id="usage-heading" className="font-display text-xl font-semibold text-ink">
        Usage, last {usage.days} days
      </h2>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Questions" value={usage.turns} />
        <StatTile label="Tokens in" value={usage.input_tokens} />
        <StatTile label="Tokens out" value={usage.output_tokens} />
        <StatTile label={`Spent this month (${currency})`} value={Number(usage.month_spend)} />
      </div>
      {usage.breaker_open && <p className="text-sm text-warning">Paused after repeated failures. It tries again by itself.</p>}
      {usage.recent.length > 0 && (
        <DataTable
          caption="Recent questions (their text is never stored here)"
          rows={usage.recent}
          columns={[
            { label: 'When', className: 'whitespace-nowrap', cell: (r) => formatTime(r.at) },
            { label: 'Role', cell: (r) => r.role },
            { label: 'Lookups', cell: (r) => r.tools.join(', ') },
            { label: 'Outcome', cell: (r) => r.outcome.replace(/_/g, ' ') },
            { label: 'Time', cell: (r) => `${r.latency_ms} ms` },
          ]}
        />
      )}
    </section>
  );
}

/** Switches, limits and usage of the assistant. The provider's key is never shown, only whether it is set. */
export function AiSettingsPage() {
  useDocumentTitle('Assistant');
  const settings = useQuery({ queryKey: ['ai-settings'], queryFn: () => api<AiSettings>('/ai/settings') });
  const usage = useQuery({ queryKey: ['ai-usage'], queryFn: () => api<AiUsage>('/ai/usage') });
  const s = settings.data;
  return (
    <>
      <PageHeader title="Assistant" intro={`${assistantName} reads and drafts. People decide.`} />
      {settings.isPending && <PageLoader />}
      {settings.isError && <ErrorNote onRetry={() => void settings.refetch()}>We could not load the settings.</ErrorNote>}
      {s && (
        <div className="flex flex-col gap-8">
          <p className="text-sm text-ink-soft">
            Provider: <strong className="text-ink">{s.provider}</strong>
            {s.chat_model && ` (${s.chat_model})`}, key {s.provider_key}.
            {s.provider === 'fake' && ' This is a practice provider with canned answers; set AI_PROVIDER on the server for a real one.'}
            {s.budget_shutoff_month && ` Switched off for ${s.budget_shutoff_month}: the budget was reached.`}
          </p>
          <SettingsForm initial={s} />
          {usage.data && <Usage usage={usage.data} currency={s.currency} />}
        </div>
      )}
    </>
  );
}
