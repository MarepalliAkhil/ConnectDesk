import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { HiddenField } from '@/components/HiddenField';
import { Button, ErrorNote, PageLoader, SelectField, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api, ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { useOpenedAt, usePublicDesk } from '@/lib/public';

/** /contact: a customer writes to the business, and it becomes a ticket. */
export function ContactFormPage() {
  useDocumentTitle('Contact us');
  const { key, desk } = usePublicDesk();
  const started_at = useOpenedAt();
  const [values, setValues] = useState({ name: '', email: '', team: '', subject: '', message: '', website: '' });
  const send = useMutation({
    mutationFn: () => {
      const { team, ...rest } = values;
      return api<{ detail: string }>('/public/contact', { method: 'POST', body: { ...rest, ...(team && { team }), desk: key, started_at } });
    },
  });
  const errors = send.error instanceof ApiError ? send.error.fieldErrors : {};
  const field = (name: 'name' | 'email' | 'subject' | 'message' | 'team') => ({
    value: values[name],
    error: errors[name],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value }),
  });
  return (
    <div className="glass-strong mx-auto w-full max-w-xl rounded-xl2 p-6 sm:p-8">
      <h1 className="font-display text-2xl font-semibold tracking-tight text-ink">
        {desk.data ? `Write to ${desk.data.name}` : 'Contact us'}
      </h1>
      {desk.isPending && <PageLoader />}
      {desk.isError && (
        <div className="mt-6">
          <ErrorNote>This address does not lead to a business. Please use the link on their website.</ErrorNote>
        </div>
      )}
      {desk.data && send.isSuccess && (
        <div className="mt-6">
          <SuccessNote>{send.data.detail}</SuccessNote>
        </div>
      )}
      {desk.data && !send.isSuccess && (
        <>
          <p className="mt-2 text-ink-soft">You get an answer by email.</p>
          <form
            noValidate
            className="mt-6 flex flex-col gap-4"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              send.mutate();
            }}
          >
            {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
            <TextField label="Your name" autoComplete="name" required {...field('name')} />
            <TextField label="Email" type="email" autoComplete="email" required {...field('email')} />
            <SelectField label="What is it about?" {...field('team')}>
              <option value="">I am not sure</option>
              {desk.data.teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </SelectField>
            <TextField label="Subject" maxLength={120} required {...field('subject')} />
            <TextAreaField label="Message" maxLength={5000} required {...field('message')} />
            <HiddenField value={values.website} onChange={(website) => setValues({ ...values, website })} />
            <Button type="submit" className="self-start" disabled={send.isPending}>
              {send.isPending ? 'Sending…' : 'Send message'}
            </Button>
          </form>
        </>
      )}
    </div>
  );
}
