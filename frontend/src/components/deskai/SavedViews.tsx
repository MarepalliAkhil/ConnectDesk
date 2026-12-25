import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { api, ApiError, problemText } from '@/lib/api';
import { useFilters, useTeams } from '@/lib/desk';
import type { SavedView } from '@/lib/deskai';
import { can } from '@/lib/policy';
import { Icon } from '../Icon';
import { Button, CheckboxField, ErrorNote, SelectField, TextField } from '../ui';

/** Filters a view may hold: the same names as the address of the inbox. */
export const VIEW_FILTERS = ['view', 'channel', 'status', 'assignee', 'team', 'tag', 'priority', 'unread', 'q'] as const;

/** A person's own filter sets, pinned first, and the ones a supervisor shared with their team. */
export function SavedViews() {
  const { user } = useAuth();
  const client = useQueryClient();
  const teams = useTeams();
  const { get, set } = useFilters();
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState('');
  const [pinned, setPinned] = useState(true);
  const [renaming, setRenaming] = useState('');
  const [newName, setNewName] = useState('');
  const views = useQuery({ queryKey: ['inbox-views'], queryFn: () => api<{ results: SavedView[] }>('/inbox/views') });
  const done = () => void client.invalidateQueries({ queryKey: ['inbox-views'] });
  const current = Object.fromEntries(VIEW_FILTERS.map((f) => [f, get(f)]).filter(([, v]) => v));
  const create = useMutation({
    mutationFn: () => api<SavedView>('/inbox/views', { method: 'POST', body: { name, filters: current, pinned } }),
    onSuccess: () => {
      setSaving(false);
      setName('');
      done();
    },
  });
  const change = useMutation({
    mutationFn: ({ v, body, path = '' }: { v: SavedView; body?: object; path?: string }) =>
      api(`/inbox/views/${v.id}${path}`, { method: path ? 'POST' : body ? 'PATCH' : 'DELETE', body }),
    onSuccess: done,
  });
  const rows = [...(views.data?.results ?? [])].sort((a, b) => Number(b.pinned) - Number(a.pinned));
  const active = (v: SavedView) => VIEW_FILTERS.every((f) => (v.filters[f] ?? '') === get(f));
  const errors = create.error instanceof ApiError ? create.error.fieldErrors : {};
  const mayShare = can(user!.role, 'inbox.views_share');
  const mine = rows.filter((v) => v.mine);
  return (
    <div className="mb-4 flex flex-col gap-2">
      {rows.length > 0 && (
        <div role="group" aria-label="My saved views" className="flex flex-wrap gap-2">
          {rows.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={active(v)}
              onClick={() => set(Object.fromEntries(VIEW_FILTERS.map((f) => [f, v.filters[f] ?? ''])))}
              className={`press inline-flex min-h-10 items-center gap-1.5 rounded-full border px-3 text-sm font-semibold ${
                active(v) ? 'border-primary bg-primary-soft text-primary-strong' : 'glass-pill text-ink-soft'
              }`}
            >
              {v.pinned && <span aria-hidden="true">★</span>}
              {v.name}
              {v.team && <span className="text-xs font-normal text-muted">· {v.team.name}</span>}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {Object.keys(current).length > 0 && !saving && (
          <Button variant="ghost" onClick={() => setSaving(true)}>
            <Icon name="plus" className="h-4 w-4" /> Save this view
          </Button>
        )}
      </div>
      {saving && (
        <form
          noValidate
          className="glass flex flex-col gap-2 rounded-xl2 p-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          {create.isError && !Object.keys(errors).length && <ErrorNote>{problemText(create.error)}</ErrorNote>}
          <TextField
            label="Name of the view"
            value={name}
            maxLength={60}
            error={errors.name ?? errors.filters}
            onChange={(e) => setName(e.target.value)}
            data-autofocus
          />
          <CheckboxField label="Pin it to the top" checked={pinned} onChange={(e) => setPinned(e.target.checked)} />
          <div className="flex gap-2">
            <Button type="submit" disabled={!name.trim() || create.isPending}>
              Save view
            </Button>
            <Button variant="ghost" onClick={() => setSaving(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {mine.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer font-semibold text-primary-strong">Edit my views</summary>
          {change.isError && (
            <ErrorNote>
              {change.error instanceof ApiError && change.error.fieldErrors.name
                ? change.error.fieldErrors.name
                : problemText(change.error)}
            </ErrorNote>
          )}
          <ul className="mt-2 flex flex-col gap-2">
            {mine.map((v) => (
              <li key={v.id} className="flex flex-wrap items-end gap-2 rounded-xl border border-ink/10 p-2">
                {renaming === v.id ? (
                  <form
                    noValidate
                    className="flex min-w-0 flex-1 flex-wrap items-end gap-2"
                    onSubmit={(e: FormEvent) => {
                      e.preventDefault();
                      change.mutate({ v, body: { name: newName } }, { onSuccess: () => setRenaming('') });
                    }}
                  >
                    <div className="min-w-0 flex-1">
                      <TextField
                        label={`New name for ${v.name}`}
                        value={newName}
                        maxLength={60}
                        onChange={(e) => setNewName(e.target.value)}
                        data-autofocus
                      />
                    </div>
                    <Button type="submit" disabled={!newName.trim() || change.isPending}>
                      Save
                    </Button>
                    <Button variant="ghost" onClick={() => setRenaming('')}>
                      Cancel
                    </Button>
                  </form>
                ) : (
                  <>
                    <span className="min-w-0 flex-1 font-semibold text-ink">{v.name}</span>
                    <Button
                      variant="ghost"
                      aria-label={`Rename ${v.name}`}
                      onClick={() => {
                        setRenaming(v.id);
                        setNewName(v.name);
                      }}
                    >
                      Rename
                    </Button>
                  </>
                )}
                {Object.keys(current).length > 0 && !active(v) && (
                  <Button
                    variant="ghost"
                    aria-label={`Use the current filters for ${v.name}`}
                    onClick={() => change.mutate({ v, body: { filters: current } })}
                  >
                    Use current filters
                  </Button>
                )}
                <Button variant="ghost" aria-pressed={v.pinned} onClick={() => change.mutate({ v, body: { pinned: !v.pinned } })}>
                  {v.pinned ? 'Unpin' : 'Pin'}
                </Button>
                {mayShare && (
                  <div className="w-44">
                    <SelectField
                      label={`Share ${v.name} with`}
                      value={v.team?.id ?? ''}
                      onChange={(e) => change.mutate({ v, body: { team: e.target.value || null }, path: '/share' })}
                    >
                      <option value="">Only me</option>
                      {teams.data?.results.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                    </SelectField>
                  </div>
                )}
                <Button variant="ghost" aria-label={`Delete ${v.name}`} onClick={() => change.mutate({ v })}>
                  <Icon name="trash" className="h-4 w-4" />
                </Button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
