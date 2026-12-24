import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { IvrCard } from '@/components/calls/IvrEditor';
import { Button, Card, CheckboxField, ErrorNote, PageHeader, PageLoader, SelectField, SuccessNote, TextField } from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { refreshCalls, type CallSettings, type QueueSettings } from '@/lib/calls';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';

const RULES = {
  wrap_up_seconds: ['Wrap-up (seconds)', 'Time for notes after a call, before the next one.'],
  ring_seconds: ['Rings for (seconds)', 'Then the call goes to somebody else, and the person is set to a break.'],
  service_level_seconds: ['Service level (seconds)', 'Calls answered within this time count as good.'],
  callback_minutes: ['Call back within (minutes)', 'Counted in business hours.'],
} as const;

function useSave() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: object) => api<CallSettings>('/phone/settings', { method: 'PUT', body }),
    onSuccess: (data) => {
      client.setQueryData(['call-settings'], data);
      refreshCalls(client);
    },
  });
}

function Rules({ settings, readOnly }: { settings: CallSettings; readOnly: boolean }) {
  const save = useSave();
  const [values, setValues] = useState(settings);
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <Card>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          const { wrap_up_seconds, ring_seconds, service_level_seconds, callback_minutes, after_hours, auto_calls } = values;
          save.mutate({ wrap_up_seconds, ring_seconds, service_level_seconds, callback_minutes, after_hours, auto_calls });
        }}
      >
        <h2 className="font-display text-lg font-semibold text-ink">Rules</h2>
        {save.isError && !Object.keys(errors).length && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
        <fieldset disabled={readOnly} className="flex min-w-0 flex-col gap-4">
          <legend className="sr-only">Rules</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            {(Object.keys(RULES) as (keyof typeof RULES)[]).map((key) => (
              <TextField
                key={key}
                label={RULES[key][0]}
                hint={RULES[key][1]}
                type="number"
                min={0}
                value={values[key]}
                error={errors[key]}
                onChange={(e) => setValues({ ...values, [key]: Number(e.target.value) })}
              />
            ))}
          </div>
          <SelectField
            label="After business hours"
            hint="Business hours and holidays are under Desk settings."
            value={values.after_hours}
            onChange={(e) => setValues({ ...values, after_hours: e.target.value as CallSettings['after_hours'] })}
          >
            <option value="voicemail">Take a voicemail</option>
            <option value="callback">Offer to call back</option>
          </SelectField>
          <CheckboxField
            label="Demo mode: invent a few calls during business hours"
            hint="Up to three every 15 minutes, made by the scheduled job (docs/TELEPHONY.md)."
            checked={values.auto_calls}
            onChange={(e) => setValues({ ...values, auto_calls: e.target.checked })}
          />
        </fieldset>
        {!readOnly && (
          <Button type="submit" className="self-start" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save rules'}
          </Button>
        )}
      </form>
    </Card>
  );
}

function Queues({ settings, readOnly }: { settings: CallSettings; readOnly: boolean }) {
  const save = useSave();
  const [queues, setQueues] = useState(settings.queues);
  const set = (team: string, change: Partial<QueueSettings>) => setQueues(queues.map((q) => (q.team === team ? { ...q, ...change } : q)));
  return (
    <Card>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate({ queues: queues.map(({ name: _, ...q }) => q) });
        }}
      >
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">Queues</h2>
          <p className="mt-1 text-sm text-muted">Every team has one. The team itself is changed under Desk settings.</p>
        </div>
        {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
        {queues.map((q) => (
          <fieldset key={q.team} disabled={readOnly} className="min-w-0 rounded-xl border border-ink/10 p-3">
            <legend className="px-1 text-sm font-semibold text-ink">{q.name}</legend>
            <div className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
              <SelectField label="Priority" value={q.priority} onChange={(e) => set(q.team, { priority: Number(e.target.value) })}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}
                    {n === 1 ? ' (answered first)' : ''}
                  </option>
                ))}
              </SelectField>
              <TextField
                label="Longest wait (seconds)"
                type="number"
                min={10}
                value={q.max_wait_seconds}
                onChange={(e) => set(q.team, { max_wait_seconds: Number(e.target.value) })}
              />
              <SelectField
                label="Then"
                value={q.overflow_team ?? ''}
                onChange={(e) => set(q.team, { overflow_team: e.target.value || null })}
              >
                <option value="">Callback list</option>
                {queues
                  .filter((other) => other.team !== q.team)
                  .map((other) => (
                    <option key={other.team} value={other.team}>
                      Moves to {other.name}
                    </option>
                  ))}
              </SelectField>
              <TextField
                label="Offer callback (seconds)"
                hint="After this wait. 0: never."
                type="number"
                min={0}
                value={q.callback_after_seconds}
                onChange={(e) => set(q.team, { callback_after_seconds: Number(e.target.value) })}
              />
            </div>
          </fieldset>
        ))}
        {!readOnly && (
          <Button type="submit" className="self-start" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save queues'}
          </Button>
        )}
      </form>
    </Card>
  );
}

export function CallSettingsPage() {
  useDocumentTitle('Call settings');
  const { user } = useAuth();
  const readOnly = !can(user!.role, 'phone.settings_update');
  const settings = useQuery({ queryKey: ['call-settings'], queryFn: () => api<CallSettings>('/phone/settings') });
  return (
    <>
      <PageHeader
        title="Call settings"
        intro={`The simulated phone line: its menu, queues and rules.${readOnly ? ' Only an admin can change them.' : ''}`}
      />
      <div className="flex flex-col gap-6">
        <IvrCard readOnly={!can(user!.role, 'ivr.manage')} />
        {settings.isPending && <PageLoader />}
        {settings.isError && <ErrorNote onRetry={() => void settings.refetch()}>We could not load the settings.</ErrorNote>}
        {settings.data && (
          <div className="grid items-start gap-6 xl:grid-cols-2">
            <Queues settings={settings.data} readOnly={readOnly} />
            <Rules settings={settings.data} readOnly={readOnly} />
          </div>
        )}
      </div>
    </>
  );
}
