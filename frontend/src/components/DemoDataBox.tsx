import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ConfirmDialog } from './ConfirmDialog';
import { Button, TextField } from './ui';
import { ApiError, api } from '@/lib/api';

/** GET/POST /api/platform/demo-data (the operator's own account only). */
export interface DemoDataStatus {
  rows: { label: string; count: number }[];
  missing_roles: string[];
  demo_mode: boolean;
  reset: { state: 'idle' | 'running' | 'done' | 'failed'; started_at: string | null; finished_at: string | null; message: string };
}

const STATE_TEXT: Record<DemoDataStatus['reset']['state'], string> = {
  idle: '',
  running: 'Rebuilding the demo data. This takes about a minute; the page updates by itself.',
  done: 'The demo data was rebuilt.',
  failed: 'The last reset stopped and changed nothing.',
};

/** The operator's Demo data box: what demo data exists, and a guarded "Reset demo data". */
export function DemoDataBox() {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState('');
  const [typoError, setTypoError] = useState('');
  const status = useQuery({
    queryKey: ['demo-data'],
    queryFn: () => api<DemoDataStatus>('/platform/demo-data'),
    refetchInterval: (q) => (q.state.data?.reset.state === 'running' ? 3000 : false),
  });
  const reset = useMutation({
    mutationFn: () => api<{ state: string }>('/platform/demo-data', { method: 'POST', body: { confirm: typed.trim() } }),
    onSuccess: () => {
      setAsking(false);
      setTyped('');
      void client.invalidateQueries({ queryKey: ['demo-data'] });
    },
  });
  const d = status.data;
  const running = d?.reset.state === 'running';
  const resetError =
    typoError || (reset.error instanceof ApiError ? reset.error.message : reset.error ? 'The reset could not be started.' : '');

  return (
    <section aria-labelledby="demo-heading" className="glass mb-8 rounded-xl2 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="demo-heading" className="font-display text-xl font-semibold text-ink">
            Demo data
          </h2>
          <p className="mt-1 max-w-prose text-sm text-ink-soft">
            Fictional accounts on the reserved <code>.example</code> domain and everything they own. A reset rebuilds only these; real
            accounts, including yours, are never deleted or changed.
          </p>
        </div>
        <Button variant="danger" onClick={() => setAsking(true)} disabled={!d?.demo_mode || running}>
          Reset demo data
        </Button>
      </div>
      {status.isPending && <p className="mt-3 text-sm text-muted">Counting the demo data…</p>}
      {status.isError && <p className="mt-3 text-sm text-danger">The demo data status could not be loaded.</p>}
      {d && (
        <>
          <p className="mt-3 text-sm font-semibold text-ink" role="status">
            {d.missing_roles.length === 0
              ? 'Ready: there is a demo account for every role.'
              : `Missing demo accounts: ${d.missing_roles.join(', ')}. Run python manage.py seed_demo.`}
          </p>
          {!d.demo_mode && <p className="mt-1 text-sm text-ink-soft">A reset needs DEMO_MODE=true on the server.</p>}
          {d.reset.state !== 'idle' && (
            <p className={`mt-1 text-sm ${d.reset.state === 'failed' ? 'text-danger' : 'text-ink-soft'}`} aria-live="polite">
              {STATE_TEXT[d.reset.state]} {d.reset.state === 'failed' && d.reset.message}
            </p>
          )}
          <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink-soft">
            {d.rows.map((r) => (
              <li key={r.label}>
                {r.label}: <span className="font-semibold tabular-nums text-ink">{r.count}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {asking && (
        <ConfirmDialog
          title="Reset the demo data?"
          okLabel="Reset demo data"
          danger
          busy={reset.isPending}
          error={resetError}
          onCancel={() => {
            setAsking(false);
            setTyped('');
            setTypoError('');
            reset.reset();
          }}
          onConfirm={() => {
            if (typed.trim() !== 'RESET') {
              setTypoError('Type RESET in capital letters to confirm.');
              return;
            }
            setTypoError('');
            reset.mutate();
          }}
        >
          <p>
            Every demo account and its data are removed and built again. Anyone signed in with a demo account is signed out. Real accounts
            are not touched. If a real record would change, the reset stops and nothing changes.
          </p>
          <div className="mt-3">
            <TextField label="Type RESET to confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </div>
        </ConfirmDialog>
      )}
    </section>
  );
}
