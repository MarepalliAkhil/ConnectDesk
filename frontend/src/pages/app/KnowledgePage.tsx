import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import { Markdown } from '@/components/deskai/Markdown';
import { SearchBox } from '@/components/SearchBox';
import {
  Badge,
  Button,
  Card,
  Chip,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  SelectField,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { api, ApiError, problemText } from '@/lib/api';
import { splitTags, useFilters } from '@/lib/desk';
import type { Article } from '@/lib/deskai';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';

type Values = { title: string; body: string; category: string; tags: string; status: Article['status']; visibility: Article['visibility'] };

const toValues = (a?: Article): Values => ({
  title: a?.title ?? '',
  body: a?.body ?? '',
  category: a?.category ?? '',
  tags: a?.tags.join(', ') ?? '',
  status: a?.status ?? 'draft',
  visibility: a?.visibility ?? 'internal',
});

function StatusBadges({ a }: { a: Pick<Article, 'status' | 'visibility'> }) {
  return (
    <>
      <Badge tone={a.status === 'published' ? 'success' : 'warning'}>{a.status === 'published' ? 'Published' : 'Draft'}</Badge>
      <Badge tone={a.visibility === 'public' ? 'info' : 'neutral'}>{a.visibility === 'public' ? 'Help centre' : 'Internal'}</Badge>
    </>
  );
}

/** Write or change an article. Only published public articles reach the help centre and replies to customers. */
function ArticleForm({ article, onDone }: { article?: Article; onDone: (a: Article) => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState(toValues(article));
  const [preview, setPreview] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      api<Article>(article ? `/kb/${article.id}` : '/kb', {
        method: article ? 'PATCH' : 'POST',
        body: { ...values, tags: splitTags(values.tags) },
      }),
    onSuccess: (a) => {
      void client.invalidateQueries({ queryKey: ['kb'] });
      onDone(a);
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = (name: keyof Values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });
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
      <TextField label="Title" value={values.title} error={errors.title} maxLength={160} onChange={set('title')} required />
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm text-muted">Markdown: ## headings, - lists, 1. steps, **bold**.</span>
        <Button variant="ghost" aria-pressed={preview} onClick={() => setPreview((v) => !v)}>
          {preview ? 'Edit' : 'Preview'}
        </Button>
      </div>
      {preview ? (
        <div className="rounded-xl border border-ink/10 p-4">
          <Markdown text={values.body || 'Nothing written yet.'} />
        </div>
      ) : (
        <TextAreaField
          label="Article"
          value={values.body}
          error={errors.body}
          className="!min-h-64 font-mono text-sm"
          onChange={set('body')}
          required
        />
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField label="Category" value={values.category} error={errors.category} onChange={set('category')} />
        <TextField label="Tags" hint="Separate them with commas." value={values.tags} error={errors.tags} onChange={set('tags')} />
        <SelectField label="Status" value={values.status} error={errors.status} onChange={set('status')}>
          <option value="draft">Draft</option>
          <option value="published">Published</option>
        </SelectField>
        <SelectField label="Who sees it" value={values.visibility} error={errors.visibility} onChange={set('visibility')}>
          <option value="internal">Internal: only the team</option>
          <option value="public">Public: the help centre</option>
        </SelectField>
      </div>
      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save article'}
      </Button>
    </form>
  );
}

/** /kb: the articles, searched by the same index that grounds suggested replies. */
export function KnowledgePage() {
  useDocumentTitle('Knowledge base');
  const { user } = useAuth();
  const navigate = useNavigate();
  const { get, set } = useFilters();
  const [creating, setCreating] = useState(false);
  const q = get('q');
  const status = get('status');
  const list = useQuery({
    queryKey: ['kb', q, status],
    queryFn: () => api<{ results: Article[] }>(`/kb?${new URLSearchParams({ ...(q && { q }), ...(status && { status }) })}`),
    placeholderData: (previous) => previous,
  });
  const mayEdit = can(user!.role, 'kb.manage');
  return (
    <>
      <PageHeader
        title="Knowledge base"
        intro="Answers the team can trust. Suggested replies cite only published help-centre articles."
        actions={
          <>
            <Link
              to="/help"
              className="press inline-flex min-h-11 items-center gap-2 rounded-xl px-4 text-sm font-semibold text-ink-soft hover:bg-ink/5"
            >
              <Icon name="external" className="h-4 w-4" /> Help centre
            </Link>
            {mayEdit && (
              <Button onClick={() => setCreating(true)}>
                <Icon name="plus" className="h-4 w-4" /> New article
              </Button>
            )}
          </>
        }
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_12rem]">
        <SearchBox label="Search articles" value={q} onSearch={(text) => set({ q: text })} />
        <SelectField label="Status" value={status} onChange={(e) => set({ status: e.target.value })}>
          <option value="">Any</option>
          <option value="published">Published</option>
          <option value="draft">Draft</option>
        </SelectField>
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the articles.</ErrorNote>}
      {list.data?.results.length === 0 && <EmptyState title="No article matches">Try other words.</EmptyState>}
      <ul className="grid gap-3 md:grid-cols-2" aria-label="Articles">
        {list.data?.results.map((a) => (
          <li key={a.id} className="glass rounded-xl2 p-4">
            <h2 className="font-display text-base font-semibold text-ink">
              <Link to={`/kb/${a.id}`} className="underline">
                {a.title}
              </Link>
            </h2>
            <p className="mt-1 flex flex-wrap items-center gap-1.5">
              <StatusBadges a={a} />
              {a.category && <Chip>{a.category}</Chip>}
            </p>
            {a.match ? (
              <p className="mt-2 line-clamp-3 break-words text-sm text-ink-soft">
                <span className="font-semibold text-ink">{a.match.heading}:</span> {a.match.excerpt.replace(/[*_`#]/g, '')}
              </p>
            ) : (
              <p className="mt-2 line-clamp-3 break-words text-sm text-ink-soft">{a.excerpt.replace(/[*_`#]/g, '')}</p>
            )}
            {a.source_ticket && <p className="mt-2 text-xs text-muted">Drafted from {a.source_ticket.number}</p>}
          </li>
        ))}
      </ul>
      {creating && (
        <Dialog title="New article" onClose={() => setCreating(false)} wide>
          <ArticleForm onDone={(a) => navigate(`/kb/${a.id}`)} />
        </Dialog>
      )}
    </>
  );
}

/** /kb/:id: one article, and its editor for admins and supervisors. */
export function ArticlePage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const article = useQuery({ queryKey: ['kb', 'one', id], queryFn: () => api<Article>(`/kb/${id}`) });
  const a = article.data;
  useDocumentTitle(a?.title);
  if (article.isPending) return <PageLoader />;
  if (!a) return <ErrorNote onRetry={() => void article.refetch()}>We could not open this article.</ErrorNote>;
  const mayEdit = can(user!.role, 'kb.manage');
  return (
    <>
      <Link to="/kb" className="mb-3 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Knowledge base
      </Link>
      <PageHeader
        title={a.title}
        intro={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadges a={a} />
            <span>
              {a.author ?? 'Someone who left'}, updated {formatDate(a.updated_at)}
            </span>
          </span>
        }
        actions={
          mayEdit && (
            <Button variant="secondary" aria-pressed={editing} onClick={() => setEditing((v) => !v)}>
              <Icon name="edit" className="h-4 w-4" /> {editing ? 'Stop editing' : 'Edit'}
            </Button>
          )
        }
      />
      {a.source_ticket && (
        <p className="mb-4 text-sm text-ink-soft">
          Drafted by Desk AI from{' '}
          <Link to={`/tickets/${a.source_ticket.id}`} className="font-semibold text-primary-strong underline">
            {a.source_ticket.number}
          </Link>
          . Check every step before you publish it.
        </p>
      )}
      <Card>
        {editing ? (
          <ArticleForm
            key={a.updated_at}
            article={a}
            onDone={(next) => {
              client.setQueryData(['kb', 'one', id], next);
              setEditing(false);
            }}
          />
        ) : (
          <Markdown text={a.body ?? ''} />
        )}
      </Card>
    </>
  );
}
