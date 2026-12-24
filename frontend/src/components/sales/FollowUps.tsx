import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import { Badge, Button, ErrorNote, SelectField, TextField } from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { can } from '@/lib/policy';
import { LEAD_PRIORITIES, localInput, refreshSales, useDialerAction, type FollowUp } from '@/lib/sales';

export function FollowUpDialog({ lead, row, onClose }: { lead?: string; row?: FollowUp; onClose: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({
    due_at: localInput(row ? new Date(row.due_at) : new Date(Date.now() + 86_400_000)),
    priority: String(row?.priority ?? 2),
    note: row?.note ?? '',
  });
  const save = useMutation({
    mutationFn: () => {
      const body = {
        due_at: values.due_at ? new Date(values.due_at).toISOString() : null,
        priority: Number(values.priority),
        note: values.note,
      };
      return row
        ? api(`/follow-ups/${row.id}`, { method: 'PATCH', body })
        : api('/follow-ups', { method: 'POST', body: { lead, ...body } });
    },
    onSuccess: () => {
      refreshSales(client);
      onClose();
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = (name: keyof typeof values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
  return (
    <Dialog title={row ? 'Move the follow-up' : 'Plan a follow-up'} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && !Object.keys(errors).length && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        <TextField
          label="Call at"
          type="datetime-local"
          hint="In your own time. You are reminded when it is due."
          value={values.due_at}
          error={errors.due_at}
          onChange={set('due_at')}
        />
        <SelectField label="Priority" value={values.priority} onChange={set('priority')}>
          {Object.entries(LEAD_PRIORITIES).map(([key, p]) => (
            <option key={key} value={key}>
              {p.label}
            </option>
          ))}
        </SelectField>
        <TextField label="Note" maxLength={300} value={values.note} error={errors.note} onChange={set('note')} />
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save follow-up'}
        </Button>
      </form>
    </Dialog>
  );
}

/** Follow-ups in the order they are due. Overdue ones are marked in words and colour. */
export function FollowUpList({ rows, compact = false }: { rows: FollowUp[]; compact?: boolean }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const navigate = useNavigate();
  const call = useDialerAction();
  const [moving, setMoving] = useState<FollowUp | null>(null);
  const finish = useMutation({
    mutationFn: (id: string) => api(`/follow-ups/${id}`, { method: 'PATCH', body: { status: 'done' } }),
    onSuccess: () => refreshSales(client),
  });
  const failed = call.isError ? call.error : finish.isError ? finish.error : null;
  return (
    <>
      {failed && <ErrorNote>{problemText(failed)}</ErrorNote>}
      <ul className="divide-y divide-ink/10">
        {rows.map((f) => (
          <li key={f.id} className={`py-3 ${f.overdue ? 'border-l-4 !border-l-danger pl-3' : ''}`}>
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <Link to={`/leads/${f.lead.id}`} className="font-semibold text-primary-strong underline">
                {f.lead.name}
              </Link>
              {f.overdue && <Badge tone="danger">Overdue</Badge>}
              {f.priority === 1 && <Badge tone="accent">High</Badge>}
            </p>
            <p className="text-sm text-ink-soft">
              {formatTime(f.due_at)}
              {f.rep.id !== user!.id && `, ${f.rep.name}`}
              {f.note && `. ${f.note}`}
            </p>
            {!compact && f.status === 'open' && can(user!.role, 'follow_ups.update') && (
              <div className="mt-2 flex flex-wrap gap-2">
                {f.rep.id === user!.id && (
                  <Button
                    disabled={call.isPending}
                    aria-label={`Call ${f.lead.name}`}
                    onClick={() => call.mutate({ path: `/follow-ups/${f.id}/call` }, { onSuccess: () => navigate('/calling') })}
                  >
                    <Icon name="phone" className="h-4 w-4" /> Call
                  </Button>
                )}
                <Button variant="secondary" aria-label={`Move the call to ${f.lead.name}`} onClick={() => setMoving(f)}>
                  Move
                </Button>
                <Button
                  variant="ghost"
                  aria-label={`Mark ${f.lead.name} as done`}
                  disabled={finish.isPending}
                  onClick={() => finish.mutate(f.id)}
                >
                  Done
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {moving && <FollowUpDialog row={moving} onClose={() => setMoving(null)} />}
    </>
  );
}
