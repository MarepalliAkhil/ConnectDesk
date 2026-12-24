import { useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { Button, Card, ErrorNote, PageHeader, SuccessNote, TextField } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { brand } from '@/lib/product';

export function OrganisationPage() {
  useDocumentTitle('Organisation');
  const { user } = useAuth();
  const client = useQueryClient();
  const [name, setName] = useState(user!.org.name);
  const save = useMutation({
    mutationFn: () => api('/org', { method: 'PATCH', body: { name: name.trim() } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['me'] });
      void client.invalidateQueries({ queryKey: ['orgs'] });
    },
  });
  return (
    <>
      <PageHeader title="Organisation" />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <form
            noValidate
            className="flex flex-col gap-4"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
            {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
            <TextField
              label="Name"
              value={name}
              error={save.error instanceof ApiError ? save.error.fieldErrors.name : undefined}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <Button type="submit" className="self-start" disabled={save.isPending || !name.trim() || name.trim() === user!.org.name}>
              Save name
            </Button>
          </form>
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">What each role may do</h2>
          <dl className="mt-3 flex flex-col gap-3">
            {brand.roles.map((r) => (
              <div key={r.key}>
                <dt className="font-semibold text-ink">{r.label}</dt>
                <dd className="text-sm text-ink-soft">{r.description}</dd>
              </div>
            ))}
          </dl>
        </Card>
      </div>
    </>
  );
}
