import { describe, expect, it } from 'vitest';
import policy from '@shared/policy.json';
import { APP_PAGES } from '@/App';
import { readVercelConfig, servesApp, vercelConfigProblems, websocketOrigin } from '../../build/vercelConfig';
import { can, canVisit, matchRoute, navFor } from './policy';
import { brand, nav, roles } from './product';

/** WCAG contrast ratio of two #RRGGBB colours. */
function contrast(a: string, b: string) {
  const light = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const [x, y] = [light(a), light(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}

const PAIRS: [text: keyof typeof brand.colors, background: keyof typeof brand.colors][] = [
  ...(['ink', 'inkSoft', 'muted', 'primaryStrong', 'accent', 'danger'] as const).flatMap((t) =>
    (['surface', 'canvas'] as const).map((b): [typeof t, typeof b] => [t, b]),
  ),
  ['ink', 'canvasDeep'],
  ['inkSoft', 'canvasDeep'],
  ['onPrimary', 'primary'],
  ['onHighlight', 'highlight'],
  ['primaryStrong', 'primarySoft'],
  ['accent', 'accentSoft'],
  ['success', 'successSoft'],
  ['danger', 'dangerSoft'],
  ['warning', 'warningSoft'],
  ['surface', 'danger'], // the danger button
  ['surface', 'ink'], // the initials
];

describe('shared/product.json', () => {
  it.each(['colors', 'colorsDark'] as const)('%s: every text colour is readable on its background (4.5:1)', (name) => {
    for (const [text, background] of PAIRS) {
      expect(contrast(brand[name][text], brand[name][background]), `${text} on ${background}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('has a policy line and a page for every menu item, and only known roles', () => {
    for (const item of nav) expect(matchRoute(item.to), item.to).toBe(item.to);
    expect(roles).toContain(brand.defaultInviteRole);
    expect(APP_PAGES.map((p) => p.path)).toContain(brand.home);
  });
});

describe('policy', () => {
  it('knows every signed-in page, and every route has a page', () => {
    const pages = APP_PAGES.map((p) => p.path);
    expect(new Set([...pages, '/for-recruiters', '/help', '/help/:slug'])).toEqual(new Set(Object.keys(policy.routes)));
  });

  it('allows exactly what the file says, for every role and page', () => {
    for (const [route, entry] of Object.entries(policy.routes)) {
      for (const role of roles) {
        const listed = entry.roles.some((r) => r === 'any' || r === 'authenticated' || r === role);
        expect(canVisit(route, role), `${role} ${route}`).toBe(listed);
        expect(navFor(role).some((item) => item.to === route)).toBe(listed && nav.some((item) => item.to === route));
      }
      expect(canVisit(route, null), `visitor ${route}`).toBe(entry.roles.includes('any'));
    }
  });

  it('refuses what it does not know', () => {
    expect(can(roles[0], 'no.such_action')).toBe(false);
    expect(canVisit('/nowhere', roles[0])).toBe(false);
    expect(can('not-a-role', 'auth.me')).toBe(false);
  });
});

describe('vercel.json', () => {
  const config = readVercelConfig('vercel.json');

  it('serves every page of the app', () => {
    const paths = [
      ...APP_PAGES.map((p) => p.path),
      ...['/login', '/register', '/forgot-password', '/reset-password', '/invite', '/for-recruiters', '/terms', '/privacy'],
      ...['/contact', '/widget', '/survey', '/help', '/help/router-lights'],
    ];
    for (const path of paths) expect(servesApp(config, path), path).toBe(true);
    expect(servesApp(config, '/nope')).toBe(false);
  });

  it('lets other websites frame the chat widget and nothing else', () => {
    // The two entries are told apart by a pattern, so check it against real paths.
    const [everything, widget] = config.headers!;
    const value = (entry: typeof widget, key: string) => entry.headers.find((h) => h.key === key)?.value;
    const matches = (path: string) => new RegExp(`^${everything.source}$`).test(path);
    expect(['/', '/login', '/dashboard', '/widget/x', '/widgets'].every(matches)).toBe(true);
    expect(matches('/widget')).toBe(false);
    expect(value(everything, 'Content-Security-Policy')).toContain("frame-ancestors 'none'");
    expect(value(everything, 'X-Frame-Options')).toBe('DENY');
    expect(widget.source).toBe('/widget');
    expect(value(widget, 'Content-Security-Policy')).toContain('frame-ancestors *');
    expect(value(widget, 'Content-Security-Policy')).toContain("script-src 'self'");
    expect(value(widget, 'X-Frame-Options')).toBeUndefined();
  });

  it('either names a real Render service or is refused at build time', () => {
    if (vercelConfigProblems(config).length) expect(JSON.stringify(config)).toContain('REPLACE-WITH-RENDER-SERVICE');
    else expect(websocketOrigin(config)).toMatch(/^wss:\/\//);
  });
});
