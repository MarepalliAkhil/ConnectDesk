import { useId } from 'react';
import { useAuth } from '@/auth/AuthContext';
import { useAppearance, type ThemeChoice } from '@/lib/appearance';
import { Icon } from './Icon';
import { Card } from './ui';

const THEMES: { value: ThemeChoice; label: string; icon: 'sun' | 'moon' | 'layers' }[] = [
  { value: 'system', label: 'Same as my device', icon: 'layers' },
  { value: 'light', label: 'Light', icon: 'sun' },
  { value: 'dark', label: 'Dark', icon: 'moon' },
];

function Toggle({ label, hint, checked, onChange }: { label: string; hint: string; checked: boolean; onChange: (value: boolean) => void }) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        <label htmlFor={id} className="font-medium text-ink">
          {label}
        </label>
        <p id={`${id}-hint`} className="text-sm text-muted">
          {hint}
        </p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-describedby={`${id}-hint`}
        onClick={() => onChange(!checked)}
        className={`relative mt-1 inline-flex h-7 w-12 shrink-0 items-center rounded-full border transition-colors ${
          checked ? 'border-ink/40 bg-primary' : 'border-ink/50 bg-ink/40'
        }`}
      >
        <span
          aria-hidden="true"
          className={`ml-0.5 inline-block h-5 w-5 rounded-full bg-surface shadow-card transition-transform ${checked ? 'translate-x-5' : ''}`}
        />
      </button>
    </div>
  );
}

/** Profile: theme, "Reduce transparency" and "Reduce motion", saved for you in this browser. */
export function AppearanceCard() {
  const { user } = useAuth();
  const [appearance, update] = useAppearance(user?.id);
  const name = useId();
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Appearance</h2>
      <p className="mt-1 text-sm text-muted">Saved for you in this browser. Your device’s own accessibility settings always apply too.</p>
      <fieldset className="mt-4">
        <legend className="text-sm font-semibold text-ink">Theme</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-3">
          {THEMES.map((t) => (
            <label
              key={t.value}
              className={`press flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-sm font-medium transition-colors ${
                appearance.theme === t.value
                  ? 'border-primary bg-primary-soft text-primary-strong'
                  : 'border-ink/15 bg-surface text-ink hover:border-primary'
              } focus-within:ring-2 focus-within:ring-primary`}
            >
              <input
                type="radio"
                name={name}
                value={t.value}
                checked={appearance.theme === t.value}
                onChange={() => update({ theme: t.value })}
                className="sr-only"
              />
              <Icon name={t.icon} className="h-4 w-4" />
              {t.label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="mt-5 flex flex-col gap-4">
        <Toggle
          label="Reduce transparency"
          hint="Solid panels instead of see-through glass. Easier to read for some people."
          checked={appearance.reduceTransparency}
          onChange={(value) => update({ reduceTransparency: value })}
        />
        <Toggle
          label="Reduce motion"
          hint="No sliding, counting or floating animations; changes happen at once."
          checked={appearance.reduceMotion}
          onChange={(value) => update({ reduceMotion: value })}
        />
      </div>
    </Card>
  );
}
