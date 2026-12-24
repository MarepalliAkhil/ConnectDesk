import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api, errorText } from '@/lib/api';
import { buttonClass, ErrorNote, SelectField } from './ui';

interface DemoConfig {
  demo_login: boolean;
  accounts: { role: string; label: string; description: string; ready: boolean }[];
  /** The fictional businesses; the first one is where the buttons lead unless another is chosen. */
  businesses?: { key: string; name: string }[];
}

/** One-click demo sign-in, one button per role. Renders nothing unless the server has it switched on
 * (DEMO_MODE and DEMO_LOGIN_ENABLED) and the demo accounts exist. */
export function DemoButtons({ title = 'Try the demo' }: { title?: string }) {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [business, setBusiness] = useState('');
  const config = useQuery({ queryKey: ['demo-config'], queryFn: () => api<DemoConfig>('/demo/config'), staleTime: 300_000 });
  const start = useMutation({
    mutationFn: (role: string) => signIn('/auth/demo-login', business ? { role, business } : { role }),
    onSuccess: (user) => navigate(user.dashboard),
  });
  const accounts = config.data?.demo_login ? config.data.accounts.filter((a) => a.ready) : [];
  if (!accounts.length) return null;
  const businesses = config.data?.businesses ?? [];
  return (
    <section aria-labelledby="demo-login-heading">
      <h2 id="demo-login-heading" className="font-display text-lg font-semibold text-ink">
        {title}
      </h2>
      <p className="mt-1 text-sm text-muted">One click, no password. The data is fictional, shared, and resets every night.</p>
      {businesses.length > 1 && (
        <div className="mt-3 max-w-xs">
          <SelectField label="Business" value={business} onChange={(e) => setBusiness(e.target.value)}>
            {businesses.map((b, i) => (
              <option key={b.key} value={i ? b.key : ''}>
                {b.name}
              </option>
            ))}
          </SelectField>
        </div>
      )}
      <ul className="mt-3 grid gap-2 sm:grid-cols-2">
        {accounts.map((a) => (
          <li key={a.role}>
            <button
              type="button"
              disabled={start.isPending}
              onClick={() => start.mutate(a.role)}
              className={buttonClass('secondary', 'h-full w-full flex-col !items-start !gap-0 text-left')}
            >
              <span>Continue as {a.label}</span>
              <span className="text-xs font-normal text-muted">{a.description}</span>
            </button>
          </li>
        ))}
      </ul>
      {start.isError && (
        <div className="mt-3">
          <ErrorNote>{errorText(start.error)}</ErrorNote>
        </div>
      )}
    </section>
  );
}
