import { useDeferredValue, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ContactDialog } from '@/components/DeskForms';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import { SearchBox } from '@/components/SearchBox';
import { Button, Chip, DataTable, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, TextField } from '@/components/ui';
import { api, ApiError, errorText, qs } from '@/lib/api';
import { useFilters } from '@/lib/desk';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import type { Company, Contact, Paginated } from '@/lib/types';

function CompanyDialog({ company, onClose }: { company?: Company; onClose: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({
    name: company?.name ?? '',
    domain: company?.domain ?? '',
    plan: company?.plan ?? '',
    size: company?.size ? String(company.size) : '',
  });
  const save = useMutation({
    mutationFn: () => {
      const body = { ...values, size: values.size ? Number(values.size) : null };
      return company ? api(`/companies/${company.id}`, { method: 'PATCH', body }) : api('/companies', { method: 'POST', body });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['companies'] });
      onClose();
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const field = (name: keyof typeof values) => ({
    value: values[name],
    error: errors[name],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <Dialog title={company ? 'Edit company' : 'New company'} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <TextField label="Name" data-autofocus required {...field('name')} />
        <TextField label="Domain" {...field('domain')} />
        <TextField label="Plan" {...field('plan')} />
        <TextField label="People" type="number" min={1} {...field('size')} />
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save company'}
        </Button>
      </form>
    </Dialog>
  );
}

function Companies() {
  const { user } = useAuth();
  const { get, set, page } = useFilters();
  const [editing, setEditing] = useState<Company | null>(null);
  const q = get('q');
  const list = useQuery({
    queryKey: ['companies', q, page],
    queryFn: () => api<Paginated<Company>>(`/companies${qs({ q, page })}`),
    placeholderData: (previous) => previous,
  });
  const mayEdit = can(user!.role, 'companies.update');
  if (list.isPending) return <PageLoader />;
  if (list.isError) return <ErrorNote onRetry={() => void list.refetch()}>We could not load the companies.</ErrorNote>;
  if (!list.data.results.length) return <EmptyState title="No company here" />;
  return (
    <>
      <DataTable
        caption="Companies"
        rows={list.data.results}
        columns={[
          { label: 'Name', cell: (c) => <span className="font-semibold text-ink">{c.name}</span> },
          { label: 'Domain', cell: (c) => c.domain },
          { label: 'Plan', cell: (c) => c.plan },
          { label: 'People', cell: (c) => c.size ?? '' },
          {
            label: 'Contacts',
            cell: (c) => (
              <Link to={`/contacts?company=${c.id}`} className="font-semibold text-primary-strong underline">
                {c.contacts}
                <span className="sr-only"> of {c.name}</span>
              </Link>
            ),
          },
          ...(mayEdit
            ? [
                {
                  label: 'Change',
                  cell: (c: Company) => (
                    <button type="button" className="icon-btn" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}>
                      <Icon name="edit" />
                    </button>
                  ),
                },
              ]
            : []),
        ]}
      />
      <Pager
        page={page}
        hasNext={Boolean(list.data.next)}
        hasPrevious={Boolean(list.data.previous)}
        onChange={(n) => set({ page: String(n) })}
      />
      {editing && <CompanyDialog company={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function Duplicates() {
  const found = useQuery({
    queryKey: ['contacts', 'duplicates'],
    queryFn: () => api<{ results: { same: string[]; contacts: Contact[] }[] }>('/contacts/duplicates'),
  });
  if (!found.data?.results.length) return null;
  const n = found.data.results.length;
  return (
    <details className="mb-5 rounded-xl border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning">
      <summary className="cursor-pointer font-semibold">
        {n} possible {n === 1 ? 'duplicate' : 'duplicates'}
      </summary>
      <ul className="mt-2 flex flex-col gap-2">
        {found.data.results.map((group) => (
          <li key={group.contacts.map((c) => c.id).join()}>
            {group.contacts.map((c, i) => (
              <span key={c.id}>
                {i > 0 && ', '}
                <Link to={`/contacts/${c.id}`} className="font-semibold underline">
                  {c.name}
                </Link>
              </span>
            ))}{' '}
            (same {group.same.join(' and ')})
          </li>
        ))}
      </ul>
    </details>
  );
}

export function ContactsPage() {
  useDocumentTitle('Contacts');
  const { user } = useAuth();
  const navigate = useNavigate();
  const { get, set, search, page } = useFilters();
  const [adding, setAdding] = useState<'contact' | 'company' | null>(null);
  const companies = get('tab') === 'companies';
  const query = useDeferredValue(search);
  const list = useQuery({
    queryKey: ['contacts', 'list', query],
    queryFn: () => api<Paginated<Contact>>(`/contacts${query ? `?${query}` : ''}`),
    placeholderData: (previous) => previous,
    enabled: !companies,
  });
  const tab = (on: boolean) =>
    `press inline-flex min-h-10 items-center rounded-full border px-4 text-sm font-semibold ${
      on ? 'border-primary bg-primary-soft text-primary-strong' : 'glass-pill text-ink-soft'
    }`;
  return (
    <>
      <PageHeader
        title="Contacts"
        intro="Your customers and the companies they work for."
        actions={
          can(user!.role, companies ? 'companies.create' : 'contacts.create') && (
            <Button onClick={() => setAdding(companies ? 'company' : 'contact')}>
              <Icon name="plus" className="h-4 w-4" /> {companies ? 'New company' : 'New contact'}
            </Button>
          )
        }
      />
      <nav aria-label="Contacts or companies" className="mb-4 flex gap-2">
        <Link to="/contacts" aria-current={companies ? undefined : 'page'} className={tab(!companies)}>
          People
        </Link>
        <Link to="/contacts?tab=companies" aria-current={companies ? 'page' : undefined} className={tab(companies)}>
          Companies
        </Link>
      </nav>
      <div className="mb-5 grid max-w-2xl gap-3 sm:grid-cols-2">
        <SearchBox
          key={companies ? 'companies' : 'contacts'}
          label={companies ? 'Search companies' : 'Name, company, email or phone'}
          value={get('q')}
          onSearch={(q) => set({ q })}
        />
        {!companies && <SearchBox label="Tag" value={get('tag')} onSearch={(tag) => set({ tag })} />}
      </div>
      {companies ? (
        <Companies />
      ) : (
        <>
          <Duplicates />
          {get('company') && (
            <p className="mb-4 text-sm text-ink-soft">
              Only one company’s contacts.{' '}
              <button type="button" className="font-semibold text-primary-strong underline" onClick={() => set({ company: '' })}>
                Show everyone
              </button>
            </p>
          )}
          {list.isPending && <PageLoader />}
          {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the contacts.</ErrorNote>}
          {list.data?.results.length === 0 && (
            <EmptyState title="Nobody here">An email address or a phone number is found only when it is complete.</EmptyState>
          )}
          <ul className="grid gap-3 md:grid-cols-2" aria-label="Contacts">
            {list.data?.results.map((c) => (
              <li key={c.id}>
                <Link to={`/contacts/${c.id}`} className="glass block h-full rounded-xl2 px-4 py-3 hover:border-primary">
                  <span className="block font-semibold text-ink">{c.name}</span>
                  <span className="block break-words text-sm text-ink-soft">
                    {[c.company?.name, c.email, c.phone].filter(Boolean).join(' · ')}
                  </span>
                  {c.tags.length > 0 && (
                    <span className="mt-2 flex flex-wrap gap-1.5">
                      {c.tags.map((t) => (
                        <Chip key={t}>{t}</Chip>
                      ))}
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
          {list.data && (
            <Pager
              page={page}
              hasNext={Boolean(list.data.next)}
              hasPrevious={Boolean(list.data.previous)}
              onChange={(n) => set({ page: String(n) })}
            />
          )}
        </>
      )}
      {adding === 'contact' && <ContactDialog onClose={() => setAdding(null)} onDone={(c) => navigate(`/contacts/${c.id}`)} />}
      {adding === 'company' && <CompanyDialog onClose={() => setAdding(null)} />}
    </>
  );
}
