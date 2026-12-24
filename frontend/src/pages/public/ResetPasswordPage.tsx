import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { PasswordStrength } from '@/components/PasswordStrength';
import { Button, ErrorNote, SuccessNote, TextField, buttonClass } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { resetSchema, validate, type Errors } from '@/lib/schemas';
import { AuthCard } from './AuthCard';

type LinkState = 'ok' | 'expired' | 'used' | 'invalid';
const BAD_TEXT: Record<Exclude<LinkState, 'ok'>, string> = {
  expired: 'This link has expired. Links work for 30 minutes, so ask for a new one.',
  used: 'This link has already been used. If you still need to change your password, ask for a new link.',
  invalid: 'This link does not work. It may be incomplete or changed. Ask for a new link.',
};

function BadLink({ state }: { state: Exclude<LinkState, 'ok'> }) {
  return (
    <div className="flex flex-col gap-4">
      <ErrorNote>{BAD_TEXT[state]}</ErrorNote>
      <Link to="/forgot-password" className={buttonClass('primary')}>
        Send a new link
      </Link>
      <Link to="/login" className="text-center font-semibold text-primary-strong underline">
        Back to sign in
      </Link>
    </div>
  );
}

export function ResetPasswordPage() {
  useDocumentTitle('Choose a new password');
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const [values, setValues] = useState({ password: '', confirm: '' });
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState('');
  const [bad, setBad] = useState<Exclude<LinkState, 'ok'> | null>(null);
  const [done, setDone] = useState(false);
  // Say straight away when a link is expired, used or changed, before anyone types a password.
  const check = useQuery({
    queryKey: ['reset-check', token],
    queryFn: () =>
      api<{ status: LinkState }>(`/auth/password-reset/check?token=${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: false,
  });
  const state: Exclude<LinkState, 'ok'> | null = !token ? 'invalid' : (bad ?? (check.data && check.data.status !== 'ok' ? check.data.status : null));

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const { data, errors: found } = validate(resetSchema, values);
    setErrors(found);
    if (!data) return;
    try {
      await api('/auth/password-reset/confirm', { method: 'POST', body: { token, password: data.password } });
      setDone(true);
    } catch (error) {
      if (error instanceof ApiError) {
        const code = (error.data as { code?: string } | null)?.code;
        if (code === 'expired' || code === 'used' || code === 'invalid') {
          setBad(code);
          return;
        }
        setErrors(error.fieldErrors);
        setFormError(error.message);
      } else setFormError(errorText(error));
    }
  };

  return (
    <AuthCard title="Choose a new password">
      {done ? (
        <div className="flex flex-col gap-4">
          <SuccessNote>Password updated. Every other device was signed out, and we emailed you to confirm.</SuccessNote>
          <Link to="/login" className={buttonClass('primary')}>
            Sign in
          </Link>
        </div>
      ) : state ? (
        <BadLink state={state} />
      ) : check.isPending ? (
        <p role="status" className="text-ink-soft">
          Checking your link…
        </p>
      ) : (
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          {formError && <ErrorNote>{formError}</ErrorNote>}
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            value={values.password}
            error={errors.password}
            onChange={(e) => setValues({ ...values, password: e.target.value })}
            required
          />
          <PasswordStrength id="password-strength" value={values.password} />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            value={values.confirm}
            error={errors.confirm}
            onChange={(e) => setValues({ ...values, confirm: e.target.value })}
            required
          />
          <Button type="submit">Update password</Button>
        </form>
      )}
    </AuthCard>
  );
}
