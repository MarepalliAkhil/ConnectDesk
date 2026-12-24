import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { PasswordStrength } from '@/components/PasswordStrength';
import { Button, CheckboxField, ErrorNote, TextField } from '@/components/ui';
import { ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { registerSchema, validate, type Errors } from '@/lib/schemas';
import { AuthCard } from './AuthCard';

const EMPTY = { full_name: '', organisation: '', email: '', password: '', accept_terms: false };

export function RegisterPage() {
  useDocumentTitle('Create account');
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState('');
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to={user.dashboard} replace />;

  const text = (name: 'full_name' | 'organisation' | 'email' | 'password') => ({
    value: values[name],
    error: errors[name],
    required: true,
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const { data, errors: found } = validate(registerSchema, values);
    setErrors(found);
    setFormError('');
    if (!data) return;
    setBusy(true);
    try {
      navigate((await signIn('/auth/register', data)).dashboard, { replace: true });
    } catch (error) {
      if (error instanceof ApiError) setErrors(error.fieldErrors);
      setFormError(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Create account" intro="You will be the admin of a new organisation. Joining an existing one? Ask its admin for an invite.">
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {formError && <ErrorNote>{formError}</ErrorNote>}
        <TextField label="Your name" autoComplete="name" {...text('full_name')} />
        <TextField label="Organisation" autoComplete="organization" {...text('organisation')} />
        <TextField label="Email" type="email" autoComplete="email" {...text('email')} />
        <TextField label="Password" type="password" autoComplete="new-password" {...text('password')} />
        <PasswordStrength value={values.password} />
        <CheckboxField
          checked={values.accept_terms}
          error={errors.accept_terms}
          onChange={(e) => setValues({ ...values, accept_terms: e.target.checked })}
          label={
            <>
              I accept the{' '}
              <Link to="/terms" className="font-semibold text-primary-strong underline">
                Terms
              </Link>{' '}
              and the{' '}
              <Link to="/privacy" className="font-semibold text-primary-strong underline">
                Privacy Policy
              </Link>
            </>
          }
        />
        <Button type="submit" disabled={busy}>
          {busy ? 'Creating…' : 'Create account'}
        </Button>
        <p className="text-sm text-ink-soft">
          Already have one?{' '}
          <Link to="/login" className="font-semibold text-primary-strong underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthCard>
  );
}
