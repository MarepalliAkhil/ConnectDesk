import { GOLDEN_RULES } from '@/lib/deskai';
import { Icon } from '../Icon';

/** The rules every Desk AI page states, in the same words as docs/AI.md. */
export function GoldenRules({ compact = false }: { compact?: boolean }) {
  if (compact) {
    return (
      <p className="flex items-start gap-2 text-xs text-muted">
        <Icon name="shield" className="mt-0.5 h-4 w-4 shrink-0" />
        <span>{GOLDEN_RULES.slice(0, 3).join(' ')}</span>
      </p>
    );
  }
  return (
    <ul className="flex flex-col gap-2 text-sm text-ink-soft" aria-label="Golden rules of Desk AI">
      {GOLDEN_RULES.map((rule) => (
        <li key={rule} className="flex items-start gap-2">
          <Icon name="shield" className="mt-0.5 h-4 w-4 shrink-0 text-primary-strong" />
          <span>{rule}</span>
        </li>
      ))}
    </ul>
  );
}
