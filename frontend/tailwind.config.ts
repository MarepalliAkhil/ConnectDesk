import type { Config } from 'tailwindcss';
import plugin from 'tailwindcss/plugin';
import product from '../shared/product.json';

/*
 * Design tokens. Every colour comes from shared/product.json: "colors" in light mode, "colorsDark" in dark
 * mode. Each becomes a CSS variable, so one class (bg-surface, text-ink) works in both.
 *   ink, inkSoft, muted     text, from strongest to quietest
 *   canvas, canvasDeep      the page; surface: panels, inputs
 *   primary...              links, focus, selected items; onPrimary: text on primary
 *   highlight               the main button and small accents; onHighlight: text on it
 *   accent, success, danger, warning, each with a ...Soft background
 * src/lib/product.test.ts checks that every text and background pair is readable (WCAG AA) in both modes.
 */
const kebab = (key: string) => key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);
const rgb = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
};
const vars = (palette: Record<string, string>) =>
  Object.fromEntries(Object.entries(palette).map(([key, hex]) => [`--c-${kebab(key)}`, rgb(hex)]));

const colors = Object.fromEntries(Object.keys(product.colors).map((key) => [kebab(key), `rgb(var(--c-${kebab(key)}) / <alpha-value>)`]));

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  // Code such as `!field.required` looks like the class `!field` to the scanner. Never generate it.
  blocklist: ['!field', '!glass', '!table'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: { ...colors, night: '#070D18' },
      fontFamily: {
        sans: ['"Inter Variable"', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Plus Jakarta Sans Variable"', '"Plus Jakarta Sans"', '"Inter Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgb(8 14 28 / 0.08)',
        glass: '0 18px 48px -24px rgb(8 14 28 / 0.4), 0 2px 6px rgb(8 14 28 / 0.06)',
        lift: '0 24px 56px -20px rgb(8 14 28 / 0.5)',
        glow: '0 0 0 1px rgb(var(--c-highlight) / 0.6), 0 10px 28px -10px rgb(var(--c-highlight) / 0.8)',
      },
      // 20 px for cards and panels (xl2), 12 px for controls (xl).
      borderRadius: { xl2: '1.25rem', xl: '0.75rem' },
      keyframes: {
        menu: { from: { transform: 'translateY(-8px)', opacity: '0' }, to: { transform: 'none', opacity: '1' } },
        shimmer: { from: { transform: 'translateX(-100%)' }, to: { transform: 'translateX(100%)' } },
        toast: { from: { transform: 'translateY(12px)', opacity: '0' }, to: { transform: 'none', opacity: '1' } },
      },
      animation: { toast: 'toast 0.28s ease-out both' },
    },
  },
  plugins: [
    plugin(({ addBase }) =>
      addBase({
        ':root': { ...vars(product.colors), colorScheme: 'light' },
        '.dark': { ...vars(product.colorsDark), colorScheme: 'dark' },
      }),
    ),
  ],
} satisfies Config;
