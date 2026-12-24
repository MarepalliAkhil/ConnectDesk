import { canVisit, matchRoute } from './policy';
import { brand, type Role } from './product';

/**
 * The `?next=` path after sign-in. Only same-site paths are allowed: it must start with one "/",
 * and backslashes and control characters are refused, because browsers read `/\evil.example`
 * as `//evil.example` (another site).
 */
export function safeNext(next: string | null): string | null {
  if (!next || !next.startsWith('/') || next.startsWith('//')) return null;
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f]/.test(next)) return null;
  return next;
}

/**
 * Where to go after signing in: the `next` page when it is a same-site path to a page this role
 * may open (an emailed link, or a deep link that sent the person to sign in), otherwise their dashboard.
 * Unknown pages and pages for another role go to the dashboard, so `next` can never be an open redirect
 * or a way to land on a page the person cannot use.
 */
export function allowedNext(next: string | null, role: Role): string | null {
  const safe = safeNext(next);
  if (!safe) return null;
  const route = matchRoute(safe);
  if (!route || route === brand.home) return null;
  return canVisit(route, role) ? safe : null;
}

export function landingFor(user: { role: Role; dashboard: string }, next: string | null): string {
  return allowedNext(next, user.role) ?? user.dashboard;
}
