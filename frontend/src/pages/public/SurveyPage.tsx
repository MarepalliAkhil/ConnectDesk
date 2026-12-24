import { useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { Button, ErrorNote, PageLoader, SuccessNote, TextAreaField } from '@/components/ui';
import { api, problemText, qs } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { AuthCard } from './AuthCard';

interface Survey {
  status: 'ok' | 'used' | 'expired' | 'invalid';
  business?: string;
  ticket?: string;
}

const GONE = {
  used: 'You already answered. Thank you!',
  expired: 'This link has expired. It works for seven days.',
  invalid: 'This link does not work. Please use the one in our latest email.',
};
const RATINGS = ['Very bad', 'Bad', 'Fine', 'Good', 'Very good'];

/** /survey?token=…: one rating and a comment, once. */
export function SurveyPage() {
  useDocumentTitle('How did we do?');
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const survey = useQuery({
    queryKey: ['survey', token],
    queryFn: () => api<Survey>(`/public/survey${qs({ token })}`),
    staleTime: Infinity,
  });
  const send = useMutation({
    mutationFn: () => api<{ detail: string }>('/public/survey', { method: 'POST', body: { token, rating, comment } }),
  });
  const s = survey.data;
  return (
    <AuthCard title="How did we do?" intro={s?.status === 'ok' && !send.isSuccess ? `${s.business}, ticket ${s.ticket}` : undefined}>
      {survey.isPending && <PageLoader />}
      {survey.isError && <ErrorNote onRetry={() => void survey.refetch()}>We could not open the survey.</ErrorNote>}
      {s && s.status !== 'ok' && <p className="text-ink-soft">{GONE[s.status]}</p>}
      {send.isSuccess && <SuccessNote>{send.data.detail}</SuccessNote>}
      {s?.status === 'ok' && !send.isSuccess && (
        <form
          noValidate
          className="flex flex-col gap-5"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (rating) send.mutate();
          }}
        >
          {send.isError && <ErrorNote>{problemText(send.error)}</ErrorNote>}
          <fieldset>
            <legend className="font-semibold text-ink">How was our help?</legend>
            <div className="mt-3 grid grid-cols-5 gap-2">
              {RATINGS.map((label, i) => (
                <label
                  key={label}
                  className={`flex min-h-16 cursor-pointer flex-col items-center justify-center rounded-xl border px-1 text-center has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary ${
                    rating === i + 1 ? 'border-primary bg-primary-soft text-primary-strong' : 'border-ink/15 text-ink'
                  }`}
                >
                  <input type="radio" name="rating" className="sr-only" checked={rating === i + 1} onChange={() => setRating(i + 1)} />
                  <span className="text-lg font-semibold">{i + 1}</span>{' '}
                  <span className="text-[11px] leading-tight">{label}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <TextAreaField label="Anything to add?" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} />
          <Button type="submit" className="self-start" disabled={!rating || send.isPending}>
            {send.isPending ? 'Sending…' : 'Send'}
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
