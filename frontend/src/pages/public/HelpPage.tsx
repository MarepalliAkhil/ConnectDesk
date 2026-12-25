import { useQuery } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { Markdown } from '@/components/deskai/Markdown';
import { Icon } from '@/components/Icon';
import { SearchBox } from '@/components/SearchBox';
import { EmptyState, ErrorNote, PageLoader } from '@/components/ui';
import { api, qs } from '@/lib/api';
import type { HelpArticle } from '@/lib/deskai';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';

const shell = 'mx-auto w-full max-w-3xl px-4 py-10 sm:px-6';
const plain = (text: string) => text.replace(/[*_`#]/g, '').replace(/\s+/g, ' ').trim();

/** /help?desk=…: the published public articles of one business, with search. */
export function HelpPage() {
  const [params, setParams] = useSearchParams();
  const desk = params.get('desk') ?? '';
  const q = params.get('q') ?? '';
  const list = useQuery({
    queryKey: ['help', desk, q],
    queryFn: () => api<{ name: string; results: HelpArticle[] }>(`/public/help${qs({ desk, q })}`),
    placeholderData: (previous) => previous,
  });
  useDocumentTitle(list.data ? `Help centre, ${list.data.name}` : 'Help centre');
  const keep = desk ? `?${new URLSearchParams({ desk })}` : '';
  return (
    <div className={shell}>
      <h1 className="font-display text-3xl font-semibold tracking-tight text-ink">{list.data ? `${list.data.name} help centre` : 'Help centre'}</h1>
      <p className="mt-2 text-muted">Answers to common questions. Can't find yours? Write to us and a person will answer.</p>
      <div className="mt-6">
        <SearchBox
          label="Search the help centre"
          value={q}
          onSearch={(text) => setParams((before) => {
            const next = new URLSearchParams(before);
            if (text) next.set('q', text);
            else next.delete('q');
            return next;
          }, { replace: true })}
        />
      </div>
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the help centre.</ErrorNote>}
      {list.data?.results.length === 0 && (
        <EmptyState title="Nothing found">
          Try other words, or{' '}
          <Link to={`/contact${keep}`} className="font-semibold text-primary-strong underline">
            ask us
          </Link>
          .
        </EmptyState>
      )}
      <ul className="mt-6 flex flex-col gap-3" aria-label="Help articles">
        {list.data?.results.map((a) => (
          <li key={a.slug} className="glass rounded-xl2 p-4">
            <h2 className="font-display text-lg font-semibold text-ink">
              <Link to={`/help/${a.slug}${keep}`} className="underline">
                {a.title}
              </Link>
            </h2>
            <p className="mt-1 line-clamp-2 break-words text-sm text-ink-soft">{plain(a.excerpt)}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** /help/:slug?desk=…: one article. */
export function HelpArticlePage() {
  const { slug = '' } = useParams();
  const [params] = useSearchParams();
  const desk = params.get('desk') ?? '';
  const article = useQuery({
    queryKey: ['help', desk, 'article', slug],
    queryFn: () => api<HelpArticle>(`/public/help/${encodeURIComponent(slug)}${qs({ desk })}`),
    retry: false,
  });
  const a = article.data;
  useDocumentTitle(a?.title);
  const keep = desk ? `?${new URLSearchParams({ desk })}` : '';
  return (
    <div className={shell}>
      <Link to={`/help${keep}`} className="mb-4 inline-flex min-h-10 items-center gap-1 text-sm font-semibold text-primary-strong">
        <Icon name="chevronLeft" className="h-4 w-4" /> Help centre
      </Link>
      {article.isPending && <PageLoader />}
      {article.isError && <ErrorNote>This article does not exist, or it is no longer public.</ErrorNote>}
      {a && (
        <article className="glass rounded-xl2 p-5 sm:p-8">
          <h1 className="font-display text-2xl font-semibold tracking-tight text-ink sm:text-3xl">{a.title}</h1>
          <p className="mt-1 text-sm text-muted">
            {a.name}, updated {formatDate(a.updated_at)}
          </p>
          <div className="mt-6">
            <Markdown text={a.body ?? ''} />
          </div>
          <p className="mt-8 text-sm text-ink-soft">
            Still stuck?{' '}
            <Link to={`/contact${keep}`} className="font-semibold text-primary-strong underline">
              Write to us
            </Link>
            .
          </p>
        </article>
      )}
    </div>
  );
}
