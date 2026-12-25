import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '@/components/Dialog';
import { Button, CheckboxField, ErrorNote, SelectField, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, problemText, qs } from '@/lib/api';
import { refreshSales, STAGES, useCampaigns, type Campaign, type Lead } from '@/lib/sales';
import type { Paginated } from '@/lib/types';

export function CampaignDialog({ campaign, onClose, onDone }: { campaign?: Campaign; onClose: () => void; onDone: (c: Campaign) => void }) {
  const client = useQueryClient();
  const list = useCampaigns();
  const [values, setValues] = useState({
    name: campaign?.name ?? '',
    script: campaign?.script ?? 'Hello {lead.first_name}, this is {agent.first_name} from {business.name}.',
    window_start: campaign?.window_start ?? '09:00',
    window_end: campaign?.window_end ?? '21:00',
  });
  const [active, setActive] = useState(campaign?.active ?? true);
  const [order, setOrder] = useState<Campaign['order']>(campaign?.order ?? 'added');
  const [reps, setReps] = useState(campaign?.reps.map((r) => r.id) ?? []);
  const save = useMutation({
    mutationFn: () => {
      const body = { ...values, active, reps, order };
      return campaign
        ? api<Campaign>(`/campaigns/${campaign.id}`, { method: 'PATCH', body })
        : api<Campaign>('/campaigns', { method: 'POST', body });
    },
    onSuccess: (saved) => {
      refreshSales(client);
      onDone(saved);
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const field = (name: keyof typeof values) => ({
    value: values[name],
    error: errors[name],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <Dialog title={campaign ? 'Edit campaign' : 'New campaign'} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        <TextField label="Name" required data-autofocus {...field('name')} />
        <div className="grid grid-cols-2 gap-4">
          <TextField label="Calls from" type="time" {...field('window_start')} />
          <TextField label="Calls until" type="time" {...field('window_end')} />
        </div>
        <p className="-mt-2 text-xs text-muted">In the time zone of each lead. Nobody is called outside these hours.</p>
        <SelectField
          label="Order of calls"
          hint="By lead score: the hottest leads first. The score is worked out again after every outcome."
          value={order}
          error={errors.order}
          onChange={(e) => setOrder(e.target.value as Campaign['order'])}
        >
          <option value="added">In the order they were added</option>
          <option value="score">Highest lead score first</option>
        </SelectField>
        <TextAreaField
          label="Script"
          hint={`You can use ${(list.data?.placeholders ?? []).map((p) => `{${p}}`).join(', ')}.`}
          {...field('script')}
        />
        <fieldset>
          <legend className="text-sm font-medium text-ink">Who calls</legend>
          <div className="grid sm:grid-cols-2">
            {list.data?.people.map((p) => (
              <CheckboxField
                key={p.id}
                label={p.name}
                checked={reps.includes(p.id)}
                onChange={(e) => setReps(e.target.checked ? [...reps, p.id] : reps.filter((id) => id !== p.id))}
              />
            ))}
          </div>
        </fieldset>
        <CheckboxField
          label="Running"
          hint="A campaign that is switched off cannot be called."
          checked={active}
          onChange={(e) => setActive(e.target.checked)}
        />
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save campaign'}
        </Button>
      </form>
    </Dialog>
  );
}

/** Adds the leads that match a filter. Leads that are in the campaign already stay as they are. */
export function AddLeadsDialog({ campaign, onClose }: { campaign: Campaign; onClose: () => void }) {
  const client = useQueryClient();
  const [filter, setFilter] = useState({ stage: 'new', tag: '', owner: '' });
  const [without, setWithout] = useState<string[]>([]);
  const found = useQuery({
    queryKey: ['leads', 'choose', filter],
    queryFn: () => api<Paginated<Lead>>(`/leads${qs({ ...filter, page_size: 200 })}`),
    placeholderData: (previous) => previous,
  });
  const leads = found.data?.results ?? [];
  const chosen = leads.filter((l) => !without.includes(l.id));
  const save = useMutation({
    mutationFn: () => api(`/campaigns/${campaign.id}`, { method: 'PATCH', body: { leads: chosen.map((l) => l.id) } }),
    onSuccess: () => {
      refreshSales(client);
      onClose();
    },
  });
  const set = (name: keyof typeof filter) => (e: { target: { value: string } }) => {
    setWithout([]);
    setFilter({ ...filter, [name]: e.target.value });
  };
  return (
    <Dialog title={`Add leads to ${campaign.name}`} onClose={onClose}>
      <div className="flex flex-col gap-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField label="Stage" value={filter.stage} onChange={set('stage')} data-autofocus>
            <option value="">Any</option>
            {Object.entries(STAGES).map(([key, s]) => (
              <option key={key} value={key}>
                {s.label}
              </option>
            ))}
          </SelectField>
          <TextField label="Tag" value={filter.tag} onChange={set('tag')} />
        </div>
        {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        {found.isError && <ErrorNote onRetry={() => void found.refetch()}>We could not load the leads.</ErrorNote>}
        <fieldset className="max-h-64 overflow-y-auto rounded-xl border border-ink/10 px-3">
          <legend className="sr-only">Leads to add</legend>
          {leads.map((l) => (
            <CheckboxField
              key={l.id}
              label={`${l.name}${l.company ? `, ${l.company}` : ''}`}
              checked={!without.includes(l.id)}
              onChange={(e) => setWithout(e.target.checked ? without.filter((id) => id !== l.id) : [...without, l.id])}
            />
          ))}
          {found.data && !leads.length && <p className="py-3 text-sm text-muted">No lead matches.</p>}
        </fieldset>
        {found.data && found.data.count > leads.length && (
          <p className="text-xs text-muted">
            The first {leads.length} of {found.data.count}. Add these, then narrow the filter for the others.
          </p>
        )}
        <Button className="self-start" disabled={!chosen.length || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? 'Adding…' : `Add ${chosen.length} ${chosen.length === 1 ? 'lead' : 'leads'}`}
        </Button>
      </div>
    </Dialog>
  );
}
