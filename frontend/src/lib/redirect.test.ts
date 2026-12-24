import { describe, expect, it } from 'vitest';
import { brand } from './product';
import { allowedNext, landingFor, safeNext } from './redirect';

const [top, bottom] = [brand.roles[0].key, brand.roles[brand.roles.length - 1].key];

describe('sign-in redirect', () => {
  it('keeps same-site paths', () => {
    expect(safeNext('/profile?tab=mine')).toBe('/profile?tab=mine');
    expect(safeNext(null)).toBeNull();
  });

  it('refuses other sites, including the backslash and control-character tricks', () => {
    for (const bad of ['https://evil.example', '//evil.example', '/\\evil.example', '/\\/evil.example', '/\t/evil.example', 'leave']) {
      expect(safeNext(bad), bad).toBeNull();
    }
  });

  it('keeps only pages the role may open', () => {
    expect(allowedNext('/audit?page=2', top)).toBe('/audit?page=2');
    expect(allowedNext('/audit', bottom)).toBeNull();
    expect(allowedNext('/no-such-page', top)).toBeNull();
    expect(allowedNext('//evil.example', top)).toBeNull();
  });

  it('lands on the dashboard otherwise', () => {
    expect(landingFor({ role: bottom, dashboard: '/dashboard' }, '/audit')).toBe('/dashboard');
    expect(landingFor({ role: bottom, dashboard: '/dashboard' }, '/profile')).toBe('/profile');
  });
});
