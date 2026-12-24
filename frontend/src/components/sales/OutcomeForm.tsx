import { useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { LEAD_PRIORITIES, localInput, OUTCOMES, refreshSales } from '@/lib/sales';

const ANSWERED = ['connected', 'interested', 'callback', 'converted', 'not_interested', 'wrong_number'];

const tomorrow = () => {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(11, 0, 0, 0);
  return d;
};

/** What came of the call. It moves the lead by the rules in Sales settings. */
export function OutcomeForm({ attempt, onSaved }: { attempt: string; onSaved?: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ outcome: '', notes: '', callback_at: localInput(tomorrow()), priority: '2' });
  const callback = values.outcome === 'callback';
  const save = useMutation({
    mutationFn: () =>
      api(`/sales/attempts/${attempt}/outcome`, {
        method: 'POST',
        body: {
          outcome: values.outcome,
          notes: values.notes,
          ...(callback &&
            values.callback_at && { callback_at: new Date(values.callback_at).toISOString(), priority: Number(values.priority) }),
        },
      }),
    onSuccess: () => {
      refreshSales(client);
      onSaved?.();
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {save.isError && !Object.keys(errors).length && <ErrorNote>{problemText(save.error)}</ErrorNote>}
      <fieldset>
        <legend className="mb-2 text-sm font-medium text-ink">Outcome</legend>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {ANSWERED.map((key) => (
            <label
              key={key}
              className="press flex min-h-11 cursor-pointer items-center justify-center rounded-xl border border-ink/15 px-2 text-center text-sm font-semibold text-ink has-[:checked]:border-primary has-[:checked]:bg-primary-soft has-[:checked]:text-primary-strong has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary"
            >
              <input
                type="radio"
                name="outcome"
                value={key}
                className="sr-only"
                checked={values.outcome === key}
                onChange={() => setValues({ ...values, outcome: key })}
              />
              {OUTCOMES[key]}
            </label>
          ))}
        </div>
        {errors.outcome && <p className="mt-1 text-sm font-medium text-danger">{errors.outcome}</p>}
      </fieldset>
      {callback && (
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            label="Call again at"
            type="datetime-local"
            hint="In your own time."
            value={values.callback_at}
            error={errors.callback_at}
            onChange={(e) => setValues({ ...values, callback_at: e.target.value })}
          />
          <SelectField label="Priority" value={values.priority} onChange={(e) => setValues({ ...values, priority: e.target.value })}>
            {Object.entries(LEAD_PRIORITIES).map(([key, p]) => (
              <option key={key} value={key}>
                {p.label}
              </option>
            ))}
          </SelectField>
        </div>
      )}
      <TextAreaField
        label="Notes"
        className="!min-h-20"
        value={values.notes}
        error={errors.notes}
        onChange={(e) => setValues({ ...values, notes: e.target.value })}
      />
      <Button type="submit" disabled={!values.outcome || save.isPending}>
        {save.isPending ? 'Saving…' : 'Save outcome'}
      </Button>
    </form>
  );
}
