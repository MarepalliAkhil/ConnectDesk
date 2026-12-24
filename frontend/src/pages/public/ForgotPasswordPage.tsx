import { useState, type FormEvent } from 'react';
import { Button, ErrorNote, SuccessNote, TextField } from '@/components/ui';
import { api, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { forgotSchema, validate, type Errors } from '@/lib/schemas';
import { AuthCard } from './AuthCard';

export function ForgotPasswordPage() {
  useDocumentTitle('Reset your password');
  const [email, setEmail] = useState('');
  const [errors, setErrors] = useState<Errors>({});
  const [sent, setSent] = useState(false);
  const [formError, setFormError] = useState('');

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const { data, errors: found } = validate(forgotSchema, { email });
    setErrors(found);
    if (!data) return;
    try {
      await api('/auth/password-reset', { method: 'POST', body: data });
      setSent(true);
    } catch (error) {
      setFormError(errorText(error));
    }
  };

  return (
    <AuthCard title="Reset your password" intro="Enter the email you sign in with. We will email you a link that works once, for 30 minutes.">
      {sent ? (
        <SuccessNote>If an account exists, we&apos;ve emailed a reset link. Check your inbox and spam folder.</SuccessNote>
      ) : (
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          {formError && <ErrorNote>{formError}</ErrorNote>}
          <TextField label="Email" type="email" autoComplete="email" value={email} error={errors.email} onChange={(e) => setEmail(e.target.value)} required />
          <Button type="submit">Send reset link</Button>
        </form>
      )}
    </AuthCard>
  );
}
