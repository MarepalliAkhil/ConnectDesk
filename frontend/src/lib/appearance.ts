import { useCallback, useEffect, useState } from 'react';
import { storageKey } from './product';

/**
 * Appearance: theme, "Reduce transparency" and "Reduce motion", chosen in Profile.
 *
 * Saved per user in this browser (`<slug>-appearance:<user id>`), plus a copy for this device
 * (`<slug>-appearance`) so the sign-in pages and public/boot.js (which sets the classes before the first
 * paint) use the last choice. Nothing is sent to the server. The OS settings count too: dark mode by
 * default when the system is dark, and the OS "reduce motion" / "reduce transparency" always apply.
 *
 * Classes on <html>: `dark` (dark theme), `solid` (no translucency), `still` (no movement).
 */
export type ThemeChoice = 'system' | 'light' | 'dark';
export interface Appearance {
  theme: ThemeChoice;
  reduceTransparency: boolean;
  reduceMotion: boolean;
}

export const DEFAULT_APPEARANCE: Appearance = { theme: 'system', reduceTransparency: false, reduceMotion: false };
export const DEVICE_KEY = storageKey('appearance');
const userKey = (id: string) => `${DEVICE_KEY}:${id}`;
const EVENT = DEVICE_KEY;

function parse(raw: string | null): Partial<Appearance> | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<Appearance>;
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readAppearance(userId?: string | null): Appearance {
  const store = storage();
  const saved = (userId && parse(store?.getItem(userKey(userId)) ?? null)) || parse(store?.getItem(DEVICE_KEY) ?? null) || {};
  return {
    theme: saved.theme === 'light' || saved.theme === 'dark' ? saved.theme : 'system',
    reduceTransparency: saved.reduceTransparency === true,
    reduceMotion: saved.reduceMotion === true,
  };
}

const media = (query: string) => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : false);

/** What the page actually uses once the OS settings are taken into account. */
export function effective(appearance: Appearance) {
  return {
    dark: appearance.theme === 'dark' || (appearance.theme === 'system' && media('(prefers-color-scheme: dark)')),
    solid: appearance.reduceTransparency || media('(prefers-reduced-transparency: reduce)'),
    still: appearance.reduceMotion || media('(prefers-reduced-motion: reduce)'),
  };
}

export function applyAppearance(appearance: Appearance) {
  const root = document.documentElement;
  const value = effective(appearance);
  root.classList.toggle('dark', value.dark);
  root.classList.toggle('solid', value.solid);
  root.classList.toggle('still', value.still);
  window.dispatchEvent(new CustomEvent(EVENT));
}

export function saveAppearance(userId: string | null | undefined, appearance: Appearance) {
  const store = storage();
  const raw = JSON.stringify(appearance);
  try {
    if (userId) store?.setItem(userKey(userId), raw);
    store?.setItem(DEVICE_KEY, raw);
  } catch {
    // storage full or blocked: the choice still applies until the page is reloaded
  }
  applyAppearance(appearance);
}

/** The person's appearance choice and a setter that saves and applies it. */
export function useAppearance(userId?: string | null): [Appearance, (patch: Partial<Appearance>) => void] {
  const [value, setValue] = useState(() => readAppearance(userId));
  useEffect(() => setValue(readAppearance(userId)), [userId]);
  const update = useCallback(
    (patch: Partial<Appearance>) => {
      setValue((current) => {
        const next = { ...current, ...patch };
        saveAppearance(userId, next);
        return next;
      });
    },
    [userId],
  );
  return [value, update];
}

/** Keeps <html> in step with the signed-in person's choice and with OS setting changes. */
export function useAppearanceSync(userId?: string | null) {
  useEffect(() => {
    const apply = () => applyAppearance(readAppearance(userId));
    apply();
    if (!window.matchMedia) return;
    const queries = ['(prefers-color-scheme: dark)', '(prefers-reduced-motion: reduce)', '(prefers-reduced-transparency: reduce)'].map(
      (q) => window.matchMedia(q),
    );
    queries.forEach((q) => q.addEventListener?.('change', apply));
    return () => queries.forEach((q) => q.removeEventListener?.('change', apply));
  }, [userId]);
}

/** True when movement should be avoided (Profile toggle or OS setting); updates live. */
export function useStill(): boolean {
  // The class is set after the first render; the OS setting is read directly so nothing animates first.
  const read = () =>
    (typeof document !== 'undefined' && document.documentElement.classList.contains('still')) || media('(prefers-reduced-motion: reduce)');
  const [still, setStill] = useState(read);
  useEffect(() => {
    const onChange = () => setStill(read());
    onChange();
    window.addEventListener(EVENT, onChange);
    return () => window.removeEventListener(EVENT, onChange);
  }, []);
  return still;
}
