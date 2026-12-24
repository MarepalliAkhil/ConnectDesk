import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { AppearanceCard } from '@/components/AppearanceCard';
import { PasswordStrength } from '@/components/PasswordStrength';
import { Button, Card, CheckboxField, ErrorNote, PageHeader, PageLoader, SuccessNote, TextField } from '@/components/ui';
import type { AiStatus } from '@/lib/ai';
import { api, ApiError, errorText } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { can } from '@/lib/policy';
import { assistantName } from '@/lib/product';
import type { Profile } from '@/lib/types';

const heading = 'font-display text-lg font-semibold text-ink';
const fieldsOf = (error: unknown) => (error instanceof ApiError ? error.fieldErrors : {});

function useSaveProfile(path: string, method: 'PATCH' | 'PUT') {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: object) => api<Profile>(path, { method, body }),
    onSuccess: (profile) => {
      client.setQueryData(['profile'], profile);
      void client.invalidateQueries({ queryKey: ['me'] });
    },
  });
}

function Details({ profile }: { profile: Profile }) {
  const [values, setValues] = useState({ full_name: profile.full_name, job_title: profile.job_title, phone: profile.phone });
  const save = useSaveProfile('/profile', 'PATCH');
  const errors = fieldsOf(save.error);
  return (
    <Card>
      <h2 className={heading}>Your details</h2>
      <p className="mt-1 text-sm text-muted">
        {profile.email}, {profile.role_label} in {profile.org.name}
      </p>
      <form
        noValidate
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate(values);
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
        <TextField
          label="Name"
          autoComplete="name"
          value={values.full_name}
          error={errors.full_name}
          onChange={(e) => setValues({ ...values, full_name: e.target.value })}
          required
        />
        <TextField
          label="Job title"
          autoComplete="organization-title"
          value={values.job_title}
          error={errors.job_title}
          onChange={(e) => setValues({ ...values, job_title: e.target.value })}
        />
        <TextField
          label="Phone"
          type="tel"
          autoComplete="tel"
          hint="Stored encrypted."
          value={values.phone}
          error={errors.phone}
          onChange={(e) => setValues({ ...values, phone: e.target.value })}
        />
        <Button type="submit" className="self-start" disabled={save.isPending}>
          Save details
        </Button>
      </form>
    </Card>
  );
}

const NO_PASSWORDS = { current_password: '', new_password: '' };

function Password() {
  const [values, setValues] = useState(NO_PASSWORDS);
  const save = useMutation({
    mutationFn: () => api('/profile/password', { method: 'POST', body: values }),
    onSuccess: () => setValues(NO_PASSWORDS),
  });
  const errors = fieldsOf(save.error);
  return (
    <Card>
      <h2 className={heading}>Password</h2>
      <form
        noValidate
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Password changed. Every other device was signed out.</SuccessNote>}
        <TextField
          label="Current password"
          type="password"
          autoComplete="current-password"
          value={values.current_password}
          error={errors.current_password}
          onChange={(e) => setValues({ ...values, current_password: e.target.value })}
          required
        />
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          value={values.new_password}
          error={errors.new_password}
          onChange={(e) => setValues({ ...values, new_password: e.target.value })}
          required
        />
        {values.new_password && <PasswordStrength value={values.new_password} />}
        <Button type="submit" className="self-start" disabled={save.isPending || !values.current_password || !values.new_password}>
          Change password
        </Button>
      </form>
    </Card>
  );
}

function NotificationSettings({ profile }: { profile: Profile }) {
  const [prefs, setPrefs] = useState(() => Object.fromEntries(profile.notification_categories.map((c) => [c.key, c.on])));
  const [quiet, setQuiet] = useState(profile.quiet_hours);
  useEffect(() => setQuiet(profile.quiet_hours), [profile.quiet_hours]);
  const save = useSaveProfile('/profile/notifications', 'PUT');
  const test = useMutation({ mutationFn: () => api('/notifications/test', { method: 'POST' }) });
  const errors = fieldsOf(save.error);
  const text = (key: 'quiet_start' | 'quiet_end' | 'digest_time' | 'time_zone') => ({
    value: quiet[key],
    error: errors[key],
    onChange: (e: { target: { value: string } }) => setQuiet({ ...quiet, [key]: e.target.value }),
  });
  return (
    <Card>
      <h2 className={heading}>Notifications</h2>
      <form
        className="mt-3 flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate({ prefs, quiet });
        }}
      >
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
        <fieldset>
          <legend className="text-sm font-semibold text-ink">Email me about</legend>
          {profile.notification_categories.map((c) => (
            <CheckboxField
              key={c.key}
              label={c.label}
              checked={prefs[c.key]}
              onChange={(e) => setPrefs({ ...prefs, [c.key]: e.target.checked })}
            />
          ))}
          <p className="text-xs text-muted">Emails about your account, such as a password reset, are always sent.</p>
        </fieldset>
        <fieldset className="flex flex-col gap-3">
          <legend className="text-sm font-semibold text-ink">Quiet hours</legend>
          <CheckboxField
            label="Hold what can wait until quiet hours end"
            checked={quiet.quiet_enabled}
            onChange={(e) => setQuiet({ ...quiet, quiet_enabled: e.target.checked })}
          />
          {quiet.quiet_enabled && (
            <div className="grid grid-cols-2 gap-3">
              <TextField label="From" type="time" {...text('quiet_start')} />
              <TextField label="Until" type="time" {...text('quiet_end')} />
              <TextField label="Morning summary at" type="time" {...text('digest_time')} />
              <TextField label="Time zone" list="time-zones" {...text('time_zone')} />
              <datalist id="time-zones">
                {Intl.supportedValuesOf('timeZone').map((zone) => (
                  <option key={zone} value={zone} />
                ))}
              </datalist>
            </div>
          )}
        </fieldset>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={save.isPending}>
            Save notifications
          </Button>
          <Button variant="secondary" disabled={test.isPending} onClick={() => test.mutate()}>
            Send me a test
          </Button>
        </div>
        {test.isError && <ErrorNote>{errorText(test.error)}</ErrorNote>}
      </form>
    </Card>
  );
}

function AssistantConsent() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ['ai-status'], queryFn: () => api<AiStatus>('/ai/status') });
  const refresh = () => client.invalidateQueries({ queryKey: ['ai-status'] });
  const withdraw = useMutation({ mutationFn: () => api('/ai/consent', { method: 'DELETE' }), onSuccess: refresh });
  const forget = useMutation({ mutationFn: () => api('/ai/memory', { method: 'DELETE' }) });
  if (!status.data) return null;
  const { consent } = status.data;
  return (
    <Card>
      <h2 className={heading}>{assistantName}</h2>
      <p className="mt-2 text-sm text-ink-soft">
        {consent.accepted
          ? 'You accepted the notice about the AI service.'
          : `You have not accepted the notice. ${assistantName} asks when you first need it.`}
      </p>
      {consent.accepted && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="secondary" disabled={forget.isPending} onClick={() => forget.mutate()}>
            Forget our conversation
          </Button>
          <Button variant="secondary" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>
            Withdraw consent
          </Button>
        </div>
      )}
      {forget.isSuccess && (
        <p role="status" className="mt-3 text-sm text-success">
          Forgotten.
        </p>
      )}
      {(withdraw.isError || forget.isError) && (
        <div className="mt-3">
          <ErrorNote>{errorText(withdraw.error ?? forget.error)}</ErrorNote>
        </div>
      )}
    </Card>
  );
}

export function ProfilePage() {
  useDocumentTitle('Profile');
  const { user } = useAuth();
  const profile = useQuery({ queryKey: ['profile'], queryFn: () => api<Profile>('/profile') });
  return (
    <>
      <PageHeader title="Profile" />
      {profile.isPending && <PageLoader />}
      {profile.isError && <ErrorNote onRetry={() => void profile.refetch()}>We could not load your profile.</ErrorNote>}
      {profile.data && (
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <div className="flex flex-col gap-6">
            <Details profile={profile.data} />
            <Password />
          </div>
          <div className="flex flex-col gap-6">
            <NotificationSettings profile={profile.data} />
            <AppearanceCard />
            {can(user!.role, 'ai.consent') && <AssistantConsent />}
          </div>
        </div>
      )}
    </>
  );
}
