import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import {
  Badge,
  Button,
  DataTable,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  Pager,
  SelectField,
  SuccessNote,
  TextField,
} from '@/components/ui';
import { api, ApiError, errorText, qs } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { brand, roles, type Role } from '@/lib/product';
import type { Invite, Member, Paginated } from '@/lib/types';

/** Nobody can hand out a role above their own (the server enforces it too). */
const grantable = (role: Role) => brand.roles.slice(Math.max(0, roles.indexOf(role)));

function RoleSelect({ mine, value, onChange, error }: { mine: Role; value: Role; onChange: (role: Role) => void; error?: string }) {
  const hint = brand.roles.find((r) => r.key === value)?.description;
  return (
    <SelectField label="Role" value={value} hint={hint} error={error} onChange={(e) => onChange(e.target.value)}>
      {grantable(mine).map((r) => (
        <option key={r.key} value={r.key}>
          {r.label}
        </option>
      ))}
    </SelectField>
  );
}

function InviteDialog({ mine, onClose, onSent }: { mine: Role; onClose: () => void; onSent: (email: string) => void }) {
  const client = useQueryClient();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>(brand.defaultInviteRole);
  const send = useMutation({
    mutationFn: () => api<Invite>('/invites', { method: 'POST', body: { email: email.trim(), role } }),
    onSuccess: (invite) => {
      void client.invalidateQueries({ queryKey: ['invites'] });
      onSent(invite.email);
      onClose();
    },
  });
  const errors = send.error instanceof ApiError ? send.error.fieldErrors : {};
  return (
    <Dialog title="Invite someone" description="They get an email with a link that works once, for seven days." onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
        <TextField
          label="Email"
          type="email"
          value={email}
          error={errors.email}
          onChange={(e) => setEmail(e.target.value)}
          data-autofocus
          required
        />
        <RoleSelect mine={mine} value={role} onChange={setRole} error={errors.role} />
        <Button type="submit" className="self-start" disabled={send.isPending || !email.trim()}>
          {send.isPending ? 'Sending…' : 'Send invite'}
        </Button>
      </form>
    </Dialog>
  );
}

function EditDialog({ member, mine, onClose }: { member: Member; mine: Role; onClose: () => void }) {
  const client = useQueryClient();
  const [role, setRole] = useState(member.role);
  const [removing, setRemoving] = useState(false);
  const save = useMutation({
    mutationFn: (body: { role?: Role; is_active?: boolean }) => api(`/members/${member.id}`, { method: 'PATCH', body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['members'] });
      onClose();
    },
  });
  if (removing)
    return (
      <ConfirmDialog
        title={`Remove ${member.full_name}?`}
        okLabel="Remove access"
        danger
        busy={save.isPending}
        error={save.isError ? errorText(save.error) : undefined}
        onConfirm={() => save.mutate({ is_active: false })}
        onCancel={onClose}
      >
        They lose access to this organisation at once. What they wrote stays, and you can restore them later.
      </ConfirmDialog>
    );
  return (
    <Dialog title={member.full_name} description={member.email} onClose={onClose}>
      <div className="flex flex-col gap-4">
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        {member.is_active ? (
          <>
            <RoleSelect mine={mine} value={role} onChange={setRole} />
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => save.mutate({ role })} disabled={save.isPending || role === member.role}>
                Save role
              </Button>
              <Button variant="secondary" onClick={() => setRemoving(true)}>
                Remove access
              </Button>
            </div>
          </>
        ) : (
          <Button className="self-start" onClick={() => save.mutate({ is_active: true })} disabled={save.isPending}>
            Restore access
          </Button>
        )}
      </div>
    </Dialog>
  );
}

function Invites() {
  const client = useQueryClient();
  const invites = useQuery({ queryKey: ['invites'], queryFn: () => api<Paginated<Invite>>('/invites') });
  const refresh = () => client.invalidateQueries({ queryKey: ['invites'] });
  const cancel = useMutation({ mutationFn: (id: string) => api(`/invites/${id}`, { method: 'DELETE' }), onSuccess: refresh });
  const again = useMutation({
    mutationFn: (i: Invite) => api('/invites', { method: 'POST', body: { email: i.email, role: i.role } }),
    onSuccess: refresh,
  });
  const error = cancel.error ?? again.error;
  if (invites.isError) return <ErrorNote onRetry={() => void invites.refetch()}>We could not load the invites.</ErrorNote>;
  if (!invites.data?.results.length) return null;
  const busy = cancel.isPending || again.isPending;
  return (
    <section aria-labelledby="invites-heading" className="mt-10 flex flex-col gap-3">
      <h2 id="invites-heading" className="font-display text-xl font-semibold text-ink">
        Open invites
      </h2>
      {error && <ErrorNote>{errorText(error)}</ErrorNote>}
      {again.isSuccess && !error && <SuccessNote>A new link is on its way. The old one no longer works.</SuccessNote>}
      <DataTable
        caption="Open invites"
        rows={invites.data.results}
        columns={[
          { label: 'Email', cell: (i) => <span className="text-ink">{i.email}</span> },
          { label: 'Role', cell: (i) => i.role_label },
          { label: 'Expires', cell: (i) => (i.expired ? <Badge tone="warning">Expired</Badge> : formatDate(i.expires_at)) },
          {
            label: 'Actions',
            cell: (i) => (
              <span className="flex gap-2">
                <Button variant="secondary" disabled={busy} onClick={() => again.mutate(i)} aria-label={`Send again to ${i.email}`}>
                  Send again
                </Button>
                <Button variant="ghost" disabled={busy} onClick={() => cancel.mutate(i.id)} aria-label={`Cancel the invite for ${i.email}`}>
                  Cancel
                </Button>
              </span>
            ),
          },
        ]}
      />
    </section>
  );
}

export function MembersPage() {
  useDocumentTitle('People');
  const { user } = useAuth();
  const mine = user!.role;
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [inviting, setInviting] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [sent, setSent] = useState('');
  const mayInvite = can(mine, 'invites.manage');
  const q = search.trim();
  const people = useQuery({
    queryKey: ['members', q, page],
    queryFn: () => api<Paginated<Member>>(`/members${qs({ q, page })}`),
    placeholderData: (previous) => previous,
  });
  return (
    <>
      <PageHeader
        title="People"
        intro={`Everyone in ${user!.org.name}.`}
        actions={
          mayInvite && (
            <Button onClick={() => setInviting(true)}>
              <Icon name="plus" className="h-4 w-4" /> Invite
            </Button>
          )
        }
      />
      {sent && (
        <div className="mb-4">
          <SuccessNote>Invite sent to {sent}.</SuccessNote>
        </div>
      )}
      <div className="mb-5 max-w-sm">
        <TextField
          label="Search people"
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      {people.isPending && <PageLoader />}
      {people.isError && <ErrorNote onRetry={() => void people.refetch()}>We could not load the people.</ErrorNote>}
      {people.data?.results.length === 0 && <EmptyState title="Nobody matches">Try a different name or email.</EmptyState>}
      {Boolean(people.data?.results.length) && (
        <DataTable
          caption="People"
          rows={people.data!.results}
          columns={[
            {
              label: 'Name',
              cell: (m) => (
                <>
                  <span className="block font-semibold text-ink">
                    {m.full_name}
                    {m.user_id === user!.id && ' (you)'}
                  </span>
                  <span className="text-muted">{m.email}</span>
                </>
              ),
            },
            { label: 'Role', cell: (m) => m.role_label },
            {
              label: 'Access',
              cell: (m) => <Badge tone={m.is_active ? 'success' : 'neutral'}>{m.is_active ? 'Active' : 'Removed'}</Badge>,
            },
            { label: 'Joined', cell: (m) => formatDate(m.joined_at) },
            ...(can(mine, 'members.update')
              ? [
                  {
                    label: 'Actions',
                    cell: (m: Member) =>
                      m.can_edit && (
                        <Button variant="secondary" onClick={() => setEditing(m)} aria-label={`Manage ${m.full_name}`}>
                          Manage
                        </Button>
                      ),
                  },
                ]
              : []),
          ]}
        />
      )}
      {people.data && (
        <Pager page={page} hasNext={Boolean(people.data.next)} hasPrevious={Boolean(people.data.previous)} onChange={setPage} />
      )}
      {mayInvite && <Invites />}
      {inviting && <InviteDialog mine={mine} onClose={() => setInviting(false)} onSent={setSent} />}
      {editing && <EditDialog member={editing} mine={mine} onClose={() => setEditing(null)} />}
    </>
  );
}
