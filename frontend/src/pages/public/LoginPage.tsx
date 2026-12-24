import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { DemoButtons } from '@/components/DemoButtons';
import { Button, ErrorNote, TextField } from '@/components/ui';
import { errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { featureOn } from '@/lib/product';
import { landingFor } from '@/lib/redirect';
import { loginSchema, validate, type Errors } from '@/lib/schemas';
import { AuthCard } from './AuthCard';

export function LoginPage() {
  useDocumentTitle('Sign in');
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [values, setValues] = useState({ email: '', password: '' });
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState('');
  const [busy, setBusy] = useState(false);
  const next = params.get('next');

  if (user) return <Navigate to={landingFor(user, next)} replace />;

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const { data, errors: found } = validate(loginSchema, values);
    setErrors(found);
    setFormError('');
    if (!data) return;
    setBusy(true);
    try {
      navigate(landingFor(await signIn('/auth/login', data), next), { replace: true });
    } catch (error) {
      setFormError(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Sign in">
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {params.get('expired') && !formError && (
          <p role="status" className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
            Your session ended. Sign in again to carry on.
          </p>
        )}
        {formError && <ErrorNote>{formError}</ErrorNote>}
        <TextField
          label="Email"
          type="email"
          autoComplete="username"
          value={values.email}
          error={errors.email}
          onChange={(e) => setValues({ ...values, email: e.target.value })}
          required
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          value={values.password}
          error={errors.password}
          onChange={(e) => setValues({ ...values, password: e.target.value })}
          required
        />
        <Button type="submit" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
        <p className="flex flex-wrap justify-between gap-2 text-sm">
          <Link to="/forgot-password" className="font-semibold text-primary-strong underline">
            Forgot your password?
          </Link>
          {featureOn('registration') && (
            <Link to="/register" className="font-semibold text-primary-strong underline">
              Create account
            </Link>
          )}
        </p>
      </form>
      <div className="mt-6 border-t border-ink/10 pt-6 empty:hidden">
        <DemoButtons />
      </div>
    </AuthCard>
  );
}
