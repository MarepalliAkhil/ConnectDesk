import { passwordScore } from '@/lib/password';

/** A password strength meter. The server still decides: at least 10 characters, not only
 * numbers, not a common password and not too close to your name or email. */
const LABELS = ['Too weak', 'Fair', 'Good', 'Strong', 'Very strong'];
const BAR = ['bg-danger', 'bg-warning', 'bg-primary', 'bg-success', 'bg-success'];

export function PasswordStrength({ value, id }: { value: string; id?: string }) {
  const score = passwordScore(value);
  const filled = value ? Math.max(1, score) : 0;
  return (
    <div id={id} className="flex flex-col gap-1.5 text-sm">
      <div className="flex gap-1" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <span key={i} className={`h-1.5 flex-1 rounded-full ${i < filled ? BAR[score] : 'bg-ink/10'}`} />
        ))}
      </div>
      <p className="text-ink-soft" aria-live="polite">
        Strength: <span className="font-semibold text-ink">{value ? LABELS[score] : 'not set yet'}</span>
      </p>
      <ul className="list-disc pl-5 text-muted">
        <li className={value.length >= 10 ? 'text-success' : ''}>At least 10 characters</li>
        <li className={value && !/^\d+$/.test(value) ? 'text-success' : ''}>Not only numbers</li>
        <li>Not a common password, and not close to your name or email (checked when you save)</li>
      </ul>
    </div>
  );
}
