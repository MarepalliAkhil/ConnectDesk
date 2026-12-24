import type { ReactNode } from 'react';
import { useNoIndex } from '@/lib/hooks';

/** The narrow panel of the sign-in family of pages. */
export function AuthCard({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  useNoIndex();
  return (
    <div className="glass-strong mx-auto w-full max-w-md rounded-xl2 p-6 sm:p-8">
      <h1 className="font-display text-2xl font-semibold tracking-tight text-ink">{title}</h1>
      {intro && <p className="mt-2 text-ink-soft">{intro}</p>}
      <div className="mt-6">{children}</div>
    </div>
  );
}
