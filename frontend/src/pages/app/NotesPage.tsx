import { useDeferredValue, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import {
  Badge,
  Button,
  CheckboxField,
  EmptyState,
  ErrorNote,
  PageHeader,
  PageLoader,
  Pager,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { api, ApiError, errorText, qs } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { noteSchema, validate, type Errors } from '@/lib/schemas';
import type { Note, Paginated, StoredFile } from '@/lib/types';

/*
 * The example module's page: list, search, a form in a dialog, a file and a confirmed delete. Copy it when
 * you add your own (docs/ADDING_A_MODULE.md).
 */
function NoteForm({ note, onClose }: { note: Note | null; onClose: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ title: note?.title ?? '', body: note?.body ?? '', pinned: note?.pinned ?? false });
  const [file, setFile] = useState<File | null>(null);
  const [removeFile, setRemoveFile] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const save = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = { ...values };
      if (file) {
        const form = new FormData();
        form.append('file', file);
        body.attachment = (await api<StoredFile>('/files', { method: 'POST', form })).id;
      } else if (removeFile) body.attachment = null;
      return note ? api(`/notes/${note.id}`, { method: 'PATCH', body }) : api('/notes', { method: 'POST', body });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['notes'] });
      void client.invalidateQueries({ queryKey: ['dashboard'] });
      onClose();
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fieldErrors : {}),
  });
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    const { data, errors: found } = validate(noteSchema, values);
    setErrors(found);
    if (data) save.mutate();
  };
  return (
    <Dialog title={note ? 'Edit note' : 'New note'} onClose={onClose}>
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <TextField
          label="Title"
          value={values.title}
          error={errors.title}
          maxLength={160}
          data-autofocus
          onChange={(e) => setValues({ ...values, title: e.target.value })}
          required
        />
        <TextAreaField
          label="Text"
          value={values.body}
          error={errors.body}
          onChange={(e) => setValues({ ...values, body: e.target.value })}
        />
        {note?.attachment && !file && (
          <CheckboxField label={`Remove ${note.attachment.name}`} checked={removeFile} onChange={(e) => setRemoveFile(e.target.checked)} />
        )}
        <TextField
          label={note?.attachment ? 'Replace the file' : 'Attach a file'}
          hint="PDF, image, Word, Excel or text, up to 5 MB."
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.xlsx,.txt,.csv,.md"
          error={errors.file ?? errors.attachment}
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        <CheckboxField
          label="Pin to the top and tell everyone"
          checked={values.pinned}
          onChange={(e) => setValues({ ...values, pinned: e.target.checked })}
        />
        <div className="flex gap-2">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save note'}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function NotesPage() {
  useDocumentTitle('Notes');
  const { user } = useAuth();
  const client = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Note | 'new' | null>(null);
  const [deleting, setDeleting] = useState<Note | null>(null);
  const q = useDeferredValue(search.trim());
  const notes = useQuery({
    queryKey: ['notes', q, page],
    queryFn: () => api<Paginated<Note>>(`/notes${qs({ q, page })}`),
    placeholderData: (previous) => previous,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/notes/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      setDeleting(null);
      setPage(1);
      void client.invalidateQueries({ queryKey: ['notes'] });
      void client.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
  const mayWrite = can(user!.role, 'notes.create');

  return (
    <>
      <PageHeader
        title="Notes"
        intro="Shared with everyone in your organisation."
        actions={
          mayWrite && (
            <Button onClick={() => setEditing('new')}>
              <Icon name="plus" className="h-4 w-4" /> New note
            </Button>
          )
        }
      />
      <div className="mb-5 max-w-sm">
        <TextField
          label="Search notes"
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      {notes.isPending && <PageLoader />}
      {notes.isError && <ErrorNote onRetry={() => void notes.refetch()}>We could not load the notes.</ErrorNote>}
      {notes.data?.results.length === 0 && (
        <EmptyState title={q ? 'No notes match' : 'No notes yet'}>
          {q ? 'Try fewer or different words.' : mayWrite ? 'Write the first one.' : 'Notes your colleagues write appear here.'}
        </EmptyState>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {notes.data?.results.map((n) => (
          <li key={n.id} className="glass flex flex-col gap-3 rounded-xl2 p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="min-w-0 break-words font-display text-lg font-semibold text-ink">{n.title}</h2>
              {n.pinned && <Badge tone="warning">Pinned</Badge>}
            </div>
            {n.body && <p className="line-clamp-6 whitespace-pre-line break-words text-ink-soft">{n.body}</p>}
            {n.attachment && (
              <a
                href={`/api/notes/${n.id}/attachment`}
                download
                className="inline-flex items-center gap-2 self-start break-all text-sm font-semibold text-primary-strong underline"
              >
                <Icon name="download" className="h-4 w-4 shrink-0" /> {n.attachment.name}
              </a>
            )}
            <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-muted">
                {n.author ?? 'Someone who left'}, {formatDate(n.updated_at)}
              </p>
              {n.can_edit && (
                <div className="flex gap-1">
                  <button type="button" className="icon-btn" aria-label={`Edit ${n.title}`} onClick={() => setEditing(n)}>
                    <Icon name="edit" />
                  </button>
                  <button type="button" className="icon-btn" aria-label={`Delete ${n.title}`} onClick={() => setDeleting(n)}>
                    <Icon name="trash" />
                  </button>
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
      {notes.data && <Pager page={page} hasNext={Boolean(notes.data.next)} hasPrevious={Boolean(notes.data.previous)} onChange={setPage} />}
      {editing && <NoteForm note={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      {deleting && (
        <ConfirmDialog
          title="Delete this note?"
          okLabel="Delete note"
          danger
          busy={remove.isPending}
          error={remove.isError ? errorText(remove.error) : undefined}
          onConfirm={() => remove.mutate(deleting.id)}
          onCancel={() => {
            remove.reset();
            setDeleting(null);
          }}
        >
          “{deleting.title}” will be gone for everyone. This cannot be undone.
        </ConfirmDialog>
      )}
    </>
  );
}
