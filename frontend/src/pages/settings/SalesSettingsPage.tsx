import { useState, type ChangeEvent, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { PlaybookEditor } from '@/components/deskai/Coaching';
import { Icon } from '@/components/Icon';
import { SearchBox } from '@/components/SearchBox';
import { Button, Card, ErrorNote, PageHeader, PageLoader, Pager, SelectField, SuccessNote, TextField } from '@/components/ui';
import { api, ApiError, problemText, qs } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { STAGES, type Rule } from '@/lib/sales';
import type { Paginated } from '@/lib/types';

const UNREACHED = ['no_answer', 'busy', 'switched_off'];

function Rules({ saved }: { saved: Rule[] }) {
  const client = useQueryClient();
  const [rules, setRules] = useState(saved);
  const save = useMutation({
    mutationFn: () =>
      api<{ results: Rule[] }>('/sales/rules', { method: 'PUT', body: { rules: rules.map(({ label: _, ...rule }) => rule) } }),
    onSuccess: (data) => client.setQueryData(['sales-rules'], data),
  });
  const set = (outcome: string, change: Partial<Rule>) => setRules(rules.map((r) => (r.outcome === outcome ? { ...r, ...change } : r)));
  return (
    <form
      noValidate
      className="mt-4 flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
      {rules.map((r) => (
        <fieldset key={r.outcome} className="min-w-0 rounded-xl border border-ink/10 p-3">
          <legend className="px-1 text-sm font-semibold text-ink">{r.label}</legend>
          <div className="grid gap-x-3 gap-y-2 sm:grid-cols-3">
            <SelectField label="New stage" value={r.stage} onChange={(e) => set(r.outcome, { stage: e.target.value })}>
              <option value="">No change</option>
              {Object.entries(STAGES).map(([key, s]) => (
                <option key={key} value={key}>
                  {s.label}
                </option>
              ))}
            </SelectField>
            {UNREACHED.includes(r.outcome) && (
              <>
                <TextField
                  label="Retry (minutes)"
                  type="number"
                  min={0}
                  hint="0: not again."
                  value={r.retry_minutes}
                  onChange={(e) => set(r.outcome, { retry_minutes: Number(e.target.value) })}
                />
                <TextField
                  label="Most tries"
                  type="number"
                  min={1}
                  max={20}
                  value={r.max_attempts}
                  onChange={(e) => set(r.outcome, { max_attempts: Number(e.target.value) })}
                />
              </>
            )}
          </div>
        </fieldset>
      ))}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save outcomes'}
      </Button>
    </form>
  );
}

interface Blocked {
  id: string;
  number: string;
  reason: string;
  added_by: string | null;
  created_at: string;
}
interface DncReport {
  added: number;
  known: number;
  errors: { row: number; message: string }[];
}

function DoNotCall() {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [q, setQ] = useState('');
  const [values, setValues] = useState({ number: '', reason: '' });
  const [removing, setRemoving] = useState<Blocked | null>(null);
  const list = useQuery({ queryKey: ['dnc', q, page], queryFn: () => api<Paginated<Blocked>>(`/dnc${qs({ q, page })}`) });
  const refresh = () => void client.invalidateQueries({ queryKey: ['dnc'] });
  const add = useMutation({
    mutationFn: () => api('/dnc', { method: 'POST', body: values }),
    onSuccess: () => {
      setValues({ number: '', reason: '' });
      refresh();
    },
  });
  const load = useMutation({
    mutationFn: (content: string) => api<DncReport>('/dnc/import', { method: 'POST', body: { content } }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/dnc/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      setRemoving(null);
      refresh();
    },
  });
  const errors = add.error instanceof ApiError ? add.error.fieldErrors : {};
  const choose = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) load.mutate(await file.text());
  };
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Do-not-call list</h2>
      <p className="mt-1 text-sm text-muted">Nobody can dial these numbers here: not the dialer, not the keypad, not a click on Call.</p>
      <form
        noValidate
        className="mt-4 flex flex-col gap-3"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        {add.isError && !Object.keys(errors).length && <ErrorNote>{problemText(add.error)}</ErrorNote>}
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            label="Number"
            type="tel"
            value={values.number}
            error={errors.number}
            onChange={(e) => setValues({ ...values, number: e.target.value })}
          />
          <TextField
            label="Reason"
            maxLength={160}
            value={values.reason}
            error={errors.reason}
            onChange={(e) => setValues({ ...values, reason: e.target.value })}
          />
        </div>
        <Button type="submit" variant="secondary" className="self-start" disabled={!values.number.trim() || add.isPending}>
          Add number
        </Button>
      </form>
      <div className="mt-4 flex flex-col gap-3">
        <TextField
          label="Import a CSV file"
          type="file"
          accept=".csv,text/csv"
          hint="With a column called phone or number, and reason if you like."
          onChange={(e) => void choose(e)}
        />
        {load.isError && <ErrorNote>{problemText(load.error)}</ErrorNote>}
        {load.data && (
          <SuccessNote>
            {load.data.added} added, {load.data.known} were on the list already.
            {load.data.errors.length > 0 && ` Not a phone number: row ${load.data.errors.map((e) => e.row).join(', ')}.`}
          </SuccessNote>
        )}
        <SearchBox
          label="Find a whole number"
          value={q}
          onSearch={(text) => {
            setPage(1);
            setQ(text);
          }}
        />
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the list.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <p className="mt-3 text-sm text-ink-soft">{q ? 'This number is not on the list.' : 'The list is empty.'}</p>
      )}
      <ul className="mt-2 divide-y divide-ink/10" aria-label="Do-not-call numbers">
        {list.data?.results.map((row) => (
          <li key={row.id} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span className="min-w-0">
              <span className="font-semibold tabular-nums text-ink">{row.number}</span>
              <span className="block break-words text-ink-soft">
                {[row.reason, row.added_by, formatDate(row.created_at)].filter(Boolean).join(', ')}
              </span>
            </span>
            <button type="button" className="icon-btn" aria-label={`Remove ${row.number}`} onClick={() => setRemoving(row)}>
              <Icon name="trash" />
            </button>
          </li>
        ))}
      </ul>
      {list.data && <Pager page={page} hasNext={Boolean(list.data.next)} hasPrevious={Boolean(list.data.previous)} onChange={setPage} />}
      {removing && (
        <ConfirmDialog
          title={`Allow calls to ${removing.number} again?`}
          okLabel="Remove from the list"
          danger
          busy={remove.isPending}
          error={remove.isError ? problemText(remove.error) : undefined}
          onConfirm={() => remove.mutate(removing.id)}
          onCancel={() => {
            remove.reset();
            setRemoving(null);
          }}
        >
          Only do this when the person agreed to be called again. It is written to the audit log.
        </ConfirmDialog>
      )}
    </Card>
  );
}

export function SalesSettingsPage() {
  useDocumentTitle('Sales settings');
  const rules = useQuery({ queryKey: ['sales-rules'], queryFn: () => api<{ results: Rule[] }>('/sales/rules') });
  return (
    <>
      <PageHeader title="Sales settings" intro="What each outcome does to a lead, who must not be called, and how to answer objections." />
      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Outcomes</h2>
          <p className="mt-1 text-sm text-muted">“Connected” never moves a lead backwards.</p>
          {rules.isPending && <PageLoader />}
          {rules.isError && <ErrorNote onRetry={() => void rules.refetch()}>We could not load the outcomes.</ErrorNote>}
          {rules.data && <Rules saved={rules.data.results} />}
        </Card>
        <DoNotCall />
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Objection playbook</h2>
          <p className="mt-1 text-sm text-muted">
            After each sales call Desk AI looks for these objections and shows your answer to the rep. It never invents one.
          </p>
          <PlaybookEditor />
        </Card>
      </div>
    </>
  );
}
