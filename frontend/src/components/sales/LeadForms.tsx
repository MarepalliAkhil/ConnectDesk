import { useState, type ChangeEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { Dialog } from '@/components/Dialog';
import { Button, ErrorNote, SelectField, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { splitTags } from '@/lib/desk';
import { can } from '@/lib/policy';
import { refreshSales, STAGES, useCampaigns, type ImportReport, type Lead } from '@/lib/sales';

const zones = () => Intl.supportedValuesOf('timeZone');
const ZoneList = () => (
  <datalist id="lead-zones">
    {zones().map((z) => (
      <option key={z} value={z} />
    ))}
  </datalist>
);

export function LeadDialog({ lead, onClose, onDone }: { lead?: Lead; onClose: () => void; onDone: (lead: Lead) => void }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const people = useCampaigns().data?.people ?? [];
  const mayGive = can(user!.role, 'leads.import'); // a rep keeps the leads they add
  const [values, setValues] = useState({
    name: lead?.name ?? '',
    phone: lead?.phone_masked ? '' : (lead?.phone ?? ''),
    email: lead?.email ?? '',
    company: lead?.company ?? '',
    source: lead?.source ?? '',
    consent_source: lead?.consent_source ?? '',
    consent_at: lead?.consent_at ?? '',
    time_zone: lead?.time_zone ?? '',
    owner: lead?.owner?.id ?? '',
    stage: lead?.stage ?? 'new',
    tags: lead?.tags.join(', ') ?? '',
    notes: lead?.notes ?? '',
  });
  const save = useMutation({
    mutationFn: () => {
      const { phone, owner, time_zone, consent_at, tags, ...rest } = values;
      const body = {
        ...rest,
        tags: splitTags(tags),
        consent_at: consent_at || null,
        ...(time_zone && { time_zone }),
        ...(mayGive && { owner: owner || null }),
        // A masked number is not sent back: an empty box leaves it as it is.
        ...((phone || !lead?.phone_masked) && { phone }),
      };
      return lead ? api<Lead>(`/leads/${lead.id}`, { method: 'PATCH', body }) : api<Lead>('/leads', { method: 'POST', body });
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
    <Dialog title={lead ? 'Edit lead' : 'New lead'} onClose={onClose}>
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
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            label="Phone"
            type="tel"
            hint={lead?.phone_masked ? `Now ${lead.phone}. Empty: stays as it is.` : undefined}
            {...field('phone')}
          />
          <TextField label="Email" type="email" {...field('email')} />
          <TextField label="Company" {...field('company')} />
          <TextField label="Source" hint="Where the lead comes from." {...field('source')} />
          <TextField label="Consent" hint="How they agreed to be called. Without it the dialer skips them." {...field('consent_source')} />
          <TextField label="Consent given on" type="date" {...field('consent_at')} />
          <TextField label="Time zone" list="lead-zones" hint="Empty: that of the desk." {...field('time_zone')} />
          <SelectField label="Stage" {...field('stage')}>
            {Object.entries(STAGES).map(([key, s]) => (
              <option key={key} value={key}>
                {s.label}
              </option>
            ))}
          </SelectField>
          {mayGive && (
            <SelectField label="Owner" {...field('owner')}>
              <option value="">Nobody</option>
              {people.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectField>
          )}
          <TextField label="Tags" hint="Separate them with commas." {...field('tags')} />
        </div>
        <ZoneList />
        <TextAreaField label="Notes" {...field('notes')} />
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save lead'}
        </Button>
      </form>
    </Dialog>
  );
}

const FIELDS: [string, string][] = [
  ['name', 'Name'],
  ['phone', 'Phone'],
  ['email', 'Email'],
  ['company', 'Company'],
  ['source', 'Source'],
  ['consent_source', 'Consent source'],
  ['consent_at', 'Consent date'],
  ['time_zone', 'Time zone'],
  ['tags', 'Tags'],
  ['notes', 'Notes'],
];

function Rows({ title, rows }: { title: string; rows: ImportReport['errors'] }) {
  if (!rows.length) return null;
  return (
    <details className="rounded-xl border border-ink/10 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-semibold text-ink">
        {title} ({rows.length})
      </summary>
      <ul className="mt-2 max-h-48 overflow-y-auto">
        {rows.map((r) => (
          <li key={r.row} className="py-0.5 text-ink-soft">
            Row {r.row}
            {r.name && `, ${r.name}`}: {r.message}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Choose a file, match its columns, look at what would happen, then import. Nothing is saved before the
 * last step. */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const client = useQueryClient();
  const campaigns = useCampaigns();
  const [file, setFile] = useState({ name: '', content: '' });
  const [options, setOptions] = useState({ consent_source: '', source: '', time_zone: '', owner: '', campaign: '' });
  const [readError, setReadError] = useState('');
  const run = useMutation({
    mutationFn: ({ content, mapping, commit }: { content: string; mapping?: Record<string, number>; commit?: boolean }) =>
      api<ImportReport>('/leads/import', {
        method: 'POST',
        body: {
          content,
          ...(mapping && { mapping }),
          ...(commit && { commit }),
          ...Object.fromEntries(Object.entries(options).filter(([, v]) => v)),
        },
      }),
    onSuccess: (report) => {
      if (report.imported) refreshSales(client);
    },
  });
  const [report, setReport] = useState<ImportReport | null>(null);
  const ask = (body: { content: string; mapping?: Record<string, number>; commit?: boolean }) => run.mutate(body, { onSuccess: setReport });
  const choose = async (e: ChangeEvent<HTMLInputElement>) => {
    const chosen = e.target.files?.[0];
    if (!chosen) return;
    setReport(null);
    setReadError('');
    if (chosen.size > 900_000) return setReadError('This file is too large. Use at most 2,000 rows at a time.');
    const content = await chosen.text();
    setFile({ name: chosen.name, content });
    ask({ content });
  };
  const map = (field: string, value: string) => {
    const mapping = { ...report!.mapping };
    if (value === '') delete mapping[field];
    else mapping[field] = Number(value);
    // Without a name or a way to reach them the server would refuse: wait for the next choice.
    if (!('name' in mapping) || !('phone' in mapping || 'email' in mapping))
      setReport({ ...report!, mapping, ready: 0, errors: [], duplicates: [] });
    else ask({ content: file.content, mapping });
  };
  const set = (name: keyof typeof options) => (e: { target: { value: string } }) => setOptions({ ...options, [name]: e.target.value });
  const errors = run.error instanceof ApiError ? run.error.fieldErrors : {};
  const done = Boolean(report?.imported);
  return (
    <Dialog wide title="Import leads" description="A CSV file with a header line, at most 2,000 rows." onClose={onClose}>
      <div className="flex flex-col gap-4">
        <TextField
          label="CSV file"
          type="file"
          accept=".csv,text/csv"
          onChange={(e) => void choose(e)}
          error={readError || errors.content}
        />
        {run.isError && !errors.content && <ErrorNote>{problemText(run.error)}</ErrorNote>}
        {done && (
          <SuccessNote>
            {report!.imported} {report!.imported === 1 ? 'lead' : 'leads'} imported. {report!.duplicates.length + report!.errors.length}{' '}
            rows were left out.
          </SuccessNote>
        )}
        {report && !done && (
          <>
            <fieldset disabled={run.isPending}>
              <legend className="mb-1 text-sm font-medium text-ink">Which column is what?</legend>
              <div className="grid gap-x-3 sm:grid-cols-2 lg:grid-cols-3">
                {FIELDS.map(([key, label]) => (
                  <SelectField key={key} label={label} value={report.mapping[key] ?? ''} onChange={(e) => map(key, e.target.value)}>
                    <option value="">Not in the file</option>
                    {report.columns.map((c, i) => (
                      <option key={i} value={i}>
                        {c || `Column ${i + 1}`}
                      </option>
                    ))}
                  </SelectField>
                ))}
              </div>
            </fieldset>
            <div className="overflow-x-auto rounded-xl border border-ink/10" role="region" aria-label="First rows of the file" tabIndex={0}>
              <table className="w-full text-left text-xs">
                <caption className="sr-only">First rows of the file</caption>
                <thead>
                  <tr>
                    {report.columns.map((c, i) => (
                      <th key={i} scope="col" className="whitespace-nowrap px-3 py-2 font-medium text-muted">
                        {c || `Column ${i + 1}`}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {report.sample.map((row, i) => (
                    <tr key={i} className="border-t border-ink/10">
                      {row.map((cell, j) => (
                        <td key={j} className="whitespace-nowrap px-3 py-1.5 text-ink-soft">
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <fieldset className="grid gap-x-3 sm:grid-cols-2 lg:grid-cols-3">
              <legend className="mb-1 text-sm font-medium text-ink">For rows that do not say it themselves</legend>
              <TextField label="Source" value={options.source} onChange={set('source')} />
              <TextField
                label="Consent source"
                hint="How they agreed to be called."
                error={errors.consent_source}
                value={options.consent_source}
                onChange={set('consent_source')}
              />
              <TextField
                label="Time zone"
                list="lead-zones"
                error={errors.time_zone}
                value={options.time_zone}
                onChange={set('time_zone')}
              />
              <SelectField label="Owner" error={errors.owner} value={options.owner} onChange={set('owner')}>
                <option value="">Nobody</option>
                {campaigns.data?.people.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </SelectField>
              <SelectField label="Add to campaign" value={options.campaign} onChange={set('campaign')}>
                <option value="">None</option>
                {campaigns.data?.results.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </SelectField>
              <ZoneList />
            </fieldset>
            <p role="status" className="text-sm text-ink">
              <strong>{report.ready}</strong> of {report.total} rows can be imported.
            </p>
            <Rows title="Duplicates, left out" rows={report.duplicates} />
            <Rows title="Rows with a problem, left out" rows={report.errors} />
            <Button
              className="self-start"
              disabled={run.isPending || !report.ready}
              onClick={() => ask({ content: file.content, mapping: report.mapping, commit: true })}
            >
              {run.isPending ? 'Working…' : `Import ${report.ready} ${report.ready === 1 ? 'lead' : 'leads'}`}
            </Button>
          </>
        )}
        {done && (
          <Button className="self-start" onClick={onClose}>
            Close
          </Button>
        )}
      </div>
    </Dialog>
  );
}
