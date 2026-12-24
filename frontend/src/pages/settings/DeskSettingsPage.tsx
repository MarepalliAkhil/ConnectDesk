import { useState, type FormEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import {
  Badge,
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
import { api, ApiError, errorText, problemText } from '@/lib/api';
import { PRIORITIES, useCanned, useTeams } from '@/lib/desk';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { refreshDesk } from '@/lib/live';
import { can } from '@/lib/policy';
import type { Canned, DeskSettings, Priority, Team, Teams } from '@/lib/types';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

const Heading = ({ children }: { children: ReactNode }) => <h2 className="font-display text-lg font-semibold text-ink">{children}</h2>;

/** Saves part of the settings; the server leaves the rest as it is. */
function useSave() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<DeskSettings>) => api<DeskSettings>('/desk/settings', { method: 'PUT', body }),
    onSuccess: (data) => {
      client.setQueryData(['desk-settings'], data);
      refreshDesk(client);
    },
  });
}

function Section({
  title,
  intro,
  save,
  onSubmit,
  readOnly,
  children,
}: {
  title: string;
  intro: string;
  save: ReturnType<typeof useSave>;
  onSubmit: () => void;
  readOnly: boolean;
  children: ReactNode;
}) {
  return (
    <Card>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          onSubmit();
        }}
      >
        <div>
          <Heading>{title}</Heading>
          <p className="mt-1 text-sm text-muted">{intro}</p>
        </div>
        {save.isError && <ErrorNote>{problemText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
        <fieldset disabled={readOnly} className="flex min-w-0 flex-col gap-4">
          <legend className="sr-only">{title}</legend>
          {children}
        </fieldset>
        {!readOnly && (
          <Button type="submit" className="self-start" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : `Save ${title.toLowerCase()}`}
          </Button>
        )}
      </form>
    </Card>
  );
}

const timeInput = 'field-glass min-h-11 rounded-xl border border-ink/15 px-2 text-sm text-ink disabled:opacity-60';

function Hours({ settings, readOnly }: { settings: DeskSettings; readOnly: boolean }) {
  const save = useSave();
  const [zone, setZone] = useState(settings.time_zone);
  const [hours, setHours] = useState(settings.hours);
  const [holidays, setHolidays] = useState(settings.holidays);
  const zones = Intl.supportedValuesOf('timeZone');
  const setDay = (day: string, clocks: [string, string] | null) => {
    const next = { ...hours };
    if (clocks) next[day] = clocks;
    else delete next[day];
    setHours(next);
  };
  return (
    <Section
      title="Business hours"
      intro="Response and solution targets count only while the desk is open."
      save={save}
      readOnly={readOnly}
      onSubmit={() => save.mutate({ time_zone: zone, hours, holidays: holidays.filter((h) => h.date && h.name.trim()) })}
    >
      <TextField label="Time zone" list="time-zones" value={zone} onChange={(e) => setZone(e.target.value)} />
      <datalist id="time-zones">
        {zones.map((z) => (
          <option key={z} value={z} />
        ))}
      </datalist>
      <ul className="flex flex-col gap-2" aria-label="Opening times">
        {DAYS.map((name, i) => {
          const day = String(i);
          const clocks = hours[day];
          return (
            <li key={name} className="flex min-h-12 flex-wrap items-center gap-x-2 gap-y-1">
              <div className="w-28">
                <CheckboxField
                  label={name}
                  checked={Boolean(clocks)}
                  onChange={(e) => setDay(day, e.target.checked ? ['09:00', '18:00'] : null)}
                />
              </div>
              {clocks ? (
                <span className="flex items-center gap-2 text-sm text-ink-soft">
                  <input
                    type="time"
                    aria-label={`${name} opens`}
                    className={timeInput}
                    value={clocks[0]}
                    onChange={(e) => setDay(day, [e.target.value, clocks[1]])}
                  />
                  to
                  <input
                    type="time"
                    aria-label={`${name} closes`}
                    className={timeInput}
                    value={clocks[1]}
                    onChange={(e) => setDay(day, [clocks[0], e.target.value])}
                  />
                </span>
              ) : (
                <span className="text-sm text-muted">Closed</span>
              )}
            </li>
          );
        })}
      </ul>
      <h3 className="font-semibold text-ink">Holidays</h3>
      <ul className="flex flex-col gap-3" aria-label="Holidays">
        {holidays.map((h, i) => {
          const set = (change: Partial<typeof h>) => setHolidays(holidays.map((x, n) => (n === i ? { ...x, ...change } : x)));
          return (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <input
                type="date"
                aria-label={`Date of holiday ${i + 1}`}
                className={timeInput}
                value={h.date}
                onChange={(e) => set({ date: e.target.value })}
              />
              <input
                type="text"
                aria-label={`Name of holiday ${i + 1}`}
                className={`${timeInput} min-w-0 flex-1`}
                value={h.name}
                maxLength={80}
                onChange={(e) => set({ name: e.target.value })}
              />
              {!readOnly && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${h.name || `holiday ${i + 1}`}`}
                  onClick={() => setHolidays(holidays.filter((_, n) => n !== i))}
                >
                  <Icon name="trash" />
                </button>
              )}
            </li>
          );
        })}
        {!holidays.length && <li className="text-sm text-muted">No holidays yet.</li>}
      </ul>
      {!readOnly && (
        <Button variant="secondary" className="self-start" onClick={() => setHolidays([...holidays, { date: '', name: '' }])}>
          <Icon name="plus" className="h-4 w-4" /> Add a holiday
        </Button>
      )}
    </Section>
  );
}

const ORDER: Priority[] = ['urgent', 'high', 'normal', 'low'];

function Targets({ settings, readOnly }: { settings: DeskSettings; readOnly: boolean }) {
  const save = useSave();
  const [targets, setTargets] = useState(settings.targets);
  return (
    <Section
      title="Targets"
      intro="In business minutes, for each priority. Open tickets move to a new target at once; solved ones keep their result."
      save={save}
      readOnly={readOnly}
      onSubmit={() => save.mutate({ targets })}
    >
      {ORDER.map((p) => (
        <div
          key={p}
          role="group"
          aria-label={PRIORITIES[p].label}
          className="grid grid-cols-2 items-center gap-3 sm:grid-cols-[6rem_1fr_1fr]"
        >
          <span className="max-sm:col-span-2">
            <Badge tone={PRIORITIES[p].tone}>{PRIORITIES[p].label}</Badge>
          </span>
          {(
            [
              ['first_response_minutes', 'First answer'],
              ['resolution_minutes', 'Solution'],
            ] as const
          ).map(([key, label]) => (
            <TextField
              key={key}
              label={label}
              type="number"
              min={1}
              value={targets[p][key] || ''}
              onChange={(e) => setTargets({ ...targets, [p]: { ...targets[p], [key]: Number(e.target.value) } })}
            />
          ))}
        </div>
      ))}
    </Section>
  );
}

function TeamDialog({ team, teams, onClose }: { team: Team | null; teams: Teams; onClose: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(team?.name ?? '');
  const [auto, setAuto] = useState(team?.auto_assign ?? false);
  const [members, setMembers] = useState(() => new Set(team?.members.map((m) => m.id)));
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), auto_assign: auto, members: [...members] };
      return team ? api(`/teams/${team.id}`, { method: 'PATCH', body }) : api('/teams', { method: 'POST', body });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['teams'] });
      refreshDesk(client);
      onClose();
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <Dialog title={team ? `Edit ${team.name}` : 'New team'} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <TextField label="Name" data-autofocus required value={name} error={errors.name} onChange={(e) => setName(e.target.value)} />
        <CheckboxField
          label="Assign new tickets in turn"
          hint="The next available person gets the ticket. People marked away are skipped. Off: someone assigns by hand."
          checked={auto}
          onChange={(e) => setAuto(e.target.checked)}
        />
        <fieldset>
          <legend className="font-semibold text-ink">People</legend>
          {teams.people.map((p) => (
            <CheckboxField
              key={p.id}
              label={p.name}
              checked={members.has(p.id)}
              onChange={(e) => {
                const next = new Set(members);
                if (e.target.checked) next.add(p.id);
                else next.delete(p.id);
                setMembers(next);
              }}
            />
          ))}
        </fieldset>
        <Button type="submit" className="self-start" disabled={save.isPending || !name.trim()}>
          {save.isPending ? 'Saving…' : 'Save team'}
        </Button>
      </form>
    </Dialog>
  );
}

function TeamsCard({ readOnly }: { readOnly: boolean }) {
  const teams = useTeams();
  const [editing, setEditing] = useState<Team | 'new' | null>(null);
  return (
    <Card>
      <Heading>Teams and assignment</Heading>
      <p className="mt-1 text-sm text-muted">Agents and sales reps see the tickets of the teams they are in.</p>
      <ul className="mt-3 divide-y divide-ink/10">
        {teams.data?.results.map((t) => (
          <li key={t.id} className="flex items-start justify-between gap-3 py-3">
            <div className="min-w-0 text-sm">
              <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                {t.name} <Badge tone={t.auto_assign ? 'info' : 'neutral'}>{t.auto_assign ? 'In turn' : 'By hand'}</Badge>
              </p>
              <p className="mt-1 text-ink-soft">
                {t.members.map((m) => (m.away ? `${m.name} (away)` : m.name)).join(', ') || 'Nobody yet'}
              </p>
            </div>
            {!readOnly && (
              <button type="button" className="icon-btn" aria-label={`Edit ${t.name}`} onClick={() => setEditing(t)}>
                <Icon name="edit" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <Button variant="secondary" className="mt-3" onClick={() => setEditing('new')}>
          <Icon name="plus" className="h-4 w-4" /> New team
        </Button>
      )}
      {editing && teams.data && (
        <TeamDialog team={editing === 'new' ? null : editing} teams={teams.data} onClose={() => setEditing(null)} />
      )}
    </Card>
  );
}

function CannedDialog({ row, placeholders, onClose }: { row: Canned | null; placeholders: string[]; onClose: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ title: row?.title ?? '', body: row?.body ?? '' });
  const save = useMutation({
    mutationFn: () =>
      row ? api(`/canned/${row.id}`, { method: 'PATCH', body: values }) : api('/canned', { method: 'POST', body: values }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['canned'] });
      onClose();
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <Dialog title={row ? 'Edit canned response' : 'New canned response'} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <TextField
          label="Title"
          data-autofocus
          required
          maxLength={80}
          value={values.title}
          error={errors.title}
          onChange={(e) => setValues({ ...values, title: e.target.value })}
        />
        <TextAreaField
          label="Text"
          required
          value={values.body}
          error={errors.body}
          onChange={(e) => setValues({ ...values, body: e.target.value })}
        />
        <p className="text-xs text-muted">
          Filled in for each customer:{' '}
          {placeholders.map((p) => (
            <code key={p} className="mr-1.5 inline-block rounded bg-ink/5 px-1">{`{${p}}`}</code>
          ))}
        </p>
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save response'}
        </Button>
      </form>
    </Dialog>
  );
}

function CannedCard({ readOnly }: { readOnly: boolean }) {
  const client = useQueryClient();
  const canned = useCanned();
  const [editing, setEditing] = useState<Canned | 'new' | null>(null);
  const [deleting, setDeleting] = useState<Canned | null>(null);
  const remove = useMutation({
    mutationFn: (id: string) => api(`/canned/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      setDeleting(null);
      void client.invalidateQueries({ queryKey: ['canned'] });
    },
  });
  return (
    <Card>
      <Heading>Canned responses</Heading>
      <p className="mt-1 text-sm text-muted">Ready answers, offered above the reply box.</p>
      <ul className="mt-3 divide-y divide-ink/10">
        {canned.data?.results.map((c) => (
          <li key={c.id} className="flex items-start justify-between gap-3 py-3">
            <div className="min-w-0 text-sm">
              <p className="font-semibold text-ink">{c.title}</p>
              <p className="mt-0.5 line-clamp-2 break-words text-ink-soft">{c.body}</p>
            </div>
            {!readOnly && (
              <span className="flex shrink-0">
                <button type="button" className="icon-btn" aria-label={`Edit ${c.title}`} onClick={() => setEditing(c)}>
                  <Icon name="edit" />
                </button>
                <button type="button" className="icon-btn" aria-label={`Delete ${c.title}`} onClick={() => setDeleting(c)}>
                  <Icon name="trash" />
                </button>
              </span>
            )}
          </li>
        ))}
        {canned.data?.results.length === 0 && <li className="py-3 text-sm text-muted">None yet.</li>}
      </ul>
      {!readOnly && (
        <Button variant="secondary" className="mt-3" onClick={() => setEditing('new')}>
          <Icon name="plus" className="h-4 w-4" /> New response
        </Button>
      )}
      {editing && (
        <CannedDialog
          row={editing === 'new' ? null : editing}
          placeholders={canned.data?.placeholders ?? []}
          onClose={() => setEditing(null)}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Delete this response?"
          okLabel="Delete response"
          danger
          busy={remove.isPending}
          error={remove.isError ? problemText(remove.error) : undefined}
          onConfirm={() => remove.mutate(deleting.id)}
          onCancel={() => {
            remove.reset();
            setDeleting(null);
          }}
        >
          “{deleting.title}” will be gone for everyone. Messages already sent stay as they are.
        </ConfirmDialog>
      )}
    </Card>
  );
}

function PublicPages({ settings, readOnly }: { settings: DeskSettings; readOnly: boolean }) {
  const save = useSave();
  const teams = useTeams();
  const [greeting, setGreeting] = useState(settings.greeting);
  const [team, setTeam] = useState(settings.default_team ?? '');
  const address = (page: string) => `${window.location.origin}/${page}?desk=${settings.public_key}`;
  const embed = `<iframe src="${address('widget')}" title="Chat with us" style="position:fixed;right:16px;bottom:16px;width:380px;height:560px;border:0"></iframe>`;
  return (
    <Section
      title="Public pages"
      intro="Where your customers reach you."
      save={save}
      readOnly={readOnly}
      onSubmit={() => save.mutate({ greeting, ...(team && { default_team: team }) })}
    >
      <p className="break-all text-sm text-ink-soft">
        Contact form:{' '}
        <a href={address('contact')} target="_blank" rel="noreferrer" className="font-semibold text-primary-strong underline">
          {address('contact')}
        </a>
      </p>
      <p className="break-all text-sm text-ink-soft">
        Chat widget:{' '}
        <a href={address('widget')} target="_blank" rel="noreferrer" className="font-semibold text-primary-strong underline">
          {address('widget')}
        </a>
      </p>
      <TextAreaField label="Put the chat on your website" readOnly value={embed} className="font-mono text-xs" />
      <TextField label="Greeting in the chat" maxLength={200} value={greeting} onChange={(e) => setGreeting(e.target.value)} />
      <SelectField label="New messages go to" value={team} onChange={(e) => setTeam(e.target.value)}>
        {teams.data?.results.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </SelectField>
    </Section>
  );
}

export function DeskSettingsPage() {
  useDocumentTitle('Desk settings');
  const { user } = useAuth();
  const settings = useQuery({ queryKey: ['desk-settings'], queryFn: () => api<DeskSettings>('/desk/settings') });
  const readOnly = !can(user!.role, 'desk.settings_update');
  const s = settings.data;
  return (
    <>
      <PageHeader
        title="Desk settings"
        intro={
          readOnly
            ? 'How the desk works. Only an admin can change it.'
            : `Teams, opening hours, targets and ready answers.${s?.holidays[0] ? ` Next listed holiday: ${s.holidays[0].name}, ${formatDate(s.holidays[0].date)}.` : ''}`
        }
      />
      {user!.org.is_demo && !readOnly && (
        <p className="mb-5 rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          In the shared demo you can change canned responses. Teams, hours, targets and public pages are for looking only.
        </p>
      )}
      {settings.isPending && <PageLoader />}
      {settings.isError && <ErrorNote onRetry={() => void settings.refetch()}>We could not load the settings.</ErrorNote>}
      {s && (
        <div className="grid items-start gap-6 xl:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-6">
            <TeamsCard readOnly={!can(user!.role, 'teams.manage')} />
            <Hours settings={s} readOnly={readOnly} />
          </div>
          <div className="flex min-w-0 flex-col gap-6">
            <Targets settings={s} readOnly={readOnly} />
            <CannedCard readOnly={!can(user!.role, 'canned.manage')} />
            <PublicPages settings={s} readOnly={readOnly} />
          </div>
        </div>
      )}
    </>
  );
}
