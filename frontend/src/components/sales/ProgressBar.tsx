import type { Progress } from '@/lib/sales';

export function Bar({ label, value, max }: { label: string; value: number; max: number }) {
  const percent = max ? Math.round((100 * value) / max) : 0;
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={percent}
      aria-valuemin={0}
      aria-valuemax={100}
      className="my-2 h-2 overflow-hidden rounded-full bg-ink/10"
    >
      <span className="block h-full rounded-full bg-primary" style={{ width: `${percent}%` }} />
    </div>
  );
}

export function ProgressBar({ name, progress }: { name: string; progress: Pick<Progress, 'total' | 'waiting' | 'converted'> }) {
  const finished = progress.total - progress.waiting;
  return (
    <div>
      <Bar label={`Progress of ${name}`} value={finished} max={progress.total} />
      <p className="text-sm text-ink-soft">
        {finished} of {progress.total} leads finished, {progress.converted} converted
      </p>
    </div>
  );
}
