import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { GoldenRules } from '@/components/deskai/GoldenRules';
import {
  Button,
  Card,
  CheckboxField,
  ErrorNote,
  PageHeader,
  PageLoader,
  SelectField,
  SuccessNote,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { useTeams } from '@/lib/desk';
import type { DeskAiSettings } from '@/lib/deskai';
import { useDocumentTitle } from '@/lib/hooks';

type Category = DeskAiSettings['categories'][number];
const words = (text: string) =>
  text
    .split(',')
    .map((w) => w.trim())
    .filter(Boolean);

function CategoriesCard({ initial }: { initial: Category[] }) {
  const client = useQueryClient();
  const teams = useTeams();
  const [rows, setRows] = useState(() => initial.map((c) => ({ ...c, text: c.keywords.join(', ') })));
  const save = useMutation({
    mutationFn: () =>
      api<DeskAiSettings>('/desk-ai/settings', {
        method: 'PUT',
        body: { categories: rows.map(({ text, ...c }) => ({ ...c, keywords: words(text) })) },
      }),
    onSuccess: (data) => client.setQueryData(['desk-ai', 'settings'], data),
  });
  const change = (i: number, values: Partial<(typeof rows)[number]>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...values } : r)));
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Triage categories</h2>
      <p className="mt-1 text-sm text-muted">The rules match these words; the AI service must choose one of these categories.</p>
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Categories saved.</SuccessNote>}
      <ul className="mt-3 flex flex-col gap-3">
        {rows.map((c, i) => (
          <li key={c.key} className="grid gap-2 rounded-xl border border-ink/10 p-3 md:grid-cols-2">
            <TextField label="Category" value={c.label} onChange={(e) => change(i, { label: e.target.value })} />
            <SelectField label={`Team for ${c.label}`} value={c.team} onChange={(e) => change(i, { team: e.target.value })}>
              {(teams.data?.results ?? [{ id: c.team, name: c.team }]).map((t) => (
                <option key={t.id} value={t.name}>
                  {t.name}
                </option>
              ))}
            </SelectField>
            <div className="md:col-span-2">
              <TextAreaField
                label={`Words for ${c.label}`}
                hint="Separate them with commas."
                className="!min-h-20"
                value={c.text}
                onChange={(e) => change(i, { text: e.target.value })}
              />
            </div>
          </li>
        ))}
      </ul>
      <Button className="mt-3" disabled={save.isPending} onClick={() => save.mutate()}>
        {save.isPending ? 'Saving…' : 'Save categories'}
      </Button>
    </Card>
  );
}

function SettingsForm({ initial }: { initial: DeskAiSettings }) {
  const client = useQueryClient();
  const [form, setForm] = useState(initial);
  const save = useMutation({
    mutationFn: () => {
      const { features, provider, preselect_at, queue_below, auto_apply, auto_apply_at, daily_calls } = form;
      return api<DeskAiSettings>('/desk-ai/settings', {
        method: 'PUT',
        body: { features, provider, preselect_at, queue_below, auto_apply, auto_apply_at, daily_calls },
      });
    },
    onSuccess: (data) => {
      client.setQueryData(['desk-ai', 'settings'], data);
      void client.invalidateQueries({ queryKey: ['desk-ai'] });
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const number = (key: 'preselect_at' | 'queue_below' | 'auto_apply_at' | 'daily_calls', label: string, hint: string, max = 100) => (
    <TextField
      label={label}
      hint={hint}
      type="number"
      min={0}
      max={max}
      value={form[key]}
      error={errors[key]}
      onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })}
    />
  );
  return (
    <form
      noValidate
      className="flex flex-col gap-5"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {save.isError && !Object.keys(errors).length && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      {save.isError && Object.keys(errors).length > 0 && <ErrorNote>{Object.values(errors)[0]}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Features</h2>
        <p className="mt-1 text-sm text-muted">Switched off, a feature disappears from every page and makes no AI calls.</p>
        <div className="mt-2 flex flex-col">
          {Object.entries(form.feature_labels).map(([key, label]) => (
            <CheckboxField
              key={key}
              label={label}
              checked={form.features[key] !== false}
              onChange={(e) => setForm({ ...form, features: { ...form.features, [key]: e.target.checked } })}
            />
          ))}
        </div>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Provider</h2>
        <div className="mt-3 max-w-md">
          <SelectField
            label="Where suggestions come from"
            hint="Rules only works with no AI service at all. The server's provider is set in its environment (AI_PROVIDER)."
            value={form.provider}
            error={errors.provider}
            onChange={(e) => setForm({ ...form, provider: e.target.value })}
          >
            {form.providers.map((p) => (
              <option key={p.value} value={p.value} disabled={!p.ready}>
                {p.label}
                {p.ready ? '' : ' (not set up)'}
              </option>
            ))}
          </SelectField>
        </div>
        <p className="mt-2 text-sm text-ink-soft">
          Budgets, the monthly cap and the circuit breaker are shared with the assistant:{' '}
          <Link to="/settings/ai" className="font-semibold text-primary-strong underline">
            AI assistant settings
          </Link>
          .
        </p>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Triage</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {number('preselect_at', 'Pre-tick from (% confidence)', 'Still waits for a person to confirm.')}
          {number('queue_below', 'Triage queue below (% confidence)', 'Unsure suggestions wait on the Triage page.')}
        </div>
        <div className="mt-3">
          <CheckboxField
            label="Apply category and tags by themselves"
            hint="Only category and tags, never priority, team or closing anything. Every automatic change is in the audit log."
            checked={form.auto_apply}
            onChange={(e) => setForm({ ...form, auto_apply: e.target.checked })}
          />
        </div>
        {form.auto_apply && (
          <div className="mt-2 max-w-xs">{number('auto_apply_at', 'Apply by themselves from (%)', 'A high bar keeps mistakes rare.')}</div>
        )}
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Limits</h2>
        <div className="mt-3 max-w-xs">
          {number('daily_calls', 'Desk AI calls per day', 'After that, rules answer for the rest of the day.', 1_000_000)}
        </div>
      </Card>
      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save settings'}
      </Button>
    </form>
  );
}

/** /settings/ai-desk (admins): which Desk AI features run, where suggestions come from, and the thresholds. */
export function DeskAiSettingsPage() {
  useDocumentTitle('Desk AI settings');
  const settings = useQuery({ queryKey: ['desk-ai', 'settings'], queryFn: () => api<DeskAiSettings>('/desk-ai/settings') });
  return (
    <>
      <PageHeader title="Desk AI settings" intro="Agent assist, triage, quality pre-scores, sales coaching and insights." />
      <Card className="mb-5">
        <h2 className="mb-2 font-display text-lg font-semibold text-ink">Golden rules</h2>
        <GoldenRules />
      </Card>
      {settings.isPending && <PageLoader />}
      {settings.isError && <ErrorNote onRetry={() => void settings.refetch()}>We could not load the settings.</ErrorNote>}
      {settings.data && (
        <div className="flex flex-col gap-5">
          <SettingsForm initial={settings.data} />
          <CategoriesCard initial={settings.data.categories} />
        </div>
      )}
    </>
  );
}
