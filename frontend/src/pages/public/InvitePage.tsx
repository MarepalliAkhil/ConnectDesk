import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { PasswordStrength } from '@/components/PasswordStrength';
import { Button, buttonClass, ErrorNote, PageLoader, TextField } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { AuthCard } from './AuthCard';

type InviteInfo = { status: 'invalid' } | { status: 'ok'; organisation: string; email: string; role_label: string; has_account: boolean };

/** /invite?token=...: join an organisation. New people choose a name and password; people who already have
 * an account confirm it with their password. */
export function InvitePage() {
  useDocumentTitle('Join an organisation');
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [values, setValues] = useState({ full_name: '', password: '' });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const info = useQuery({
    queryKey: ['invite', token],
    queryFn: () => api<InviteInfo>(`/auth/invite?token=${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    staleTime: Infinity,
  });
  const fields = error instanceof ApiError ? error.fieldErrors : {};

  if (token && info.isPending) return <PageLoader />;
  if (info.isError)
    return (
      <AuthCard title="Join an organisation">
        <ErrorNote onRetry={() => void info.refetch()}>We could not check this invite.</ErrorNote>
      </AuthCard>
    );
  if (!info.data || info.data.status !== 'ok')
    return (
      <AuthCard title="This invite does not work" intro="It has expired, was cancelled or was already used. Ask the person who invited you for a new one.">
        <Link to="/login" className={buttonClass('secondary')}>
          Go to sign in
        </Link>
      </AuthCard>
    );
  const invite = info.data;

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { token, password: values.password, ...(invite.has_account ? {} : { full_name: values.full_name.trim() }) };
      navigate((await signIn('/auth/invite/accept', body)).dashboard, { replace: true });
    } catch (failure) {
      setError(failure);
      setBusy(false);
    }
  };

  return (
    <AuthCard
      title={`Join ${invite.organisation}`}
      intro={
        <>
          You are invited as <strong>{invite.role_label}</strong>, with <strong className="break-words">{invite.email}</strong>.
        </>
      }
    >
      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        {user && user.email !== invite.email && (
          <p className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
            You are signed in as {user.email}. Joining signs you in as {invite.email} instead.
          </p>
        )}
        {error !== null && <ErrorNote>{errorText(error)}</ErrorNote>}
        {!invite.has_account && (
          <TextField
            label="Your name"
            autoComplete="name"
            minLength={2}
            value={values.full_name}
            error={fields.full_name}
            onChange={(e) => setValues({ ...values, full_name: e.target.value })}
            required
          />
        )}
        <TextField
          label={invite.has_account ? 'Your password' : 'Choose a password'}
          hint={invite.has_account ? 'You already have an account with this email. Its password confirms it is you.' : undefined}
          type="password"
          autoComplete={invite.has_account ? 'current-password' : 'new-password'}
          value={values.password}
          error={fields.password}
          onChange={(e) => setValues({ ...values, password: e.target.value })}
          required
        />
        {!invite.has_account && <PasswordStrength value={values.password} />}
        <Button type="submit" disabled={busy}>
          {busy ? 'Joining…' : 'Join'}
        </Button>
      </form>
    </AuthCard>
  );
}
