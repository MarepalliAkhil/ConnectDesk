import policy from '@shared/policy.json';
import { featureOn, nav, roles, type NavItem, type Role } from './product';

/**
 * The same shared/policy.json the API enforces, used here only to decide what to show. Deny by default: an
 * unknown page, role or action is refused, and so is anything behind a feature that is switched off.
 */
interface Entry {
  roles: string[];
  feature?: string;
}
const routes = policy.routes as Record<string, Entry>;
const actions = policy.actions as Record<string, Entry>;

function allows(entry: Entry | undefined, role: Role | null): boolean {
  if (!entry || (entry.feature && !featureOn(entry.feature))) return false;
  if (entry.roles.includes('any')) return true;
  if (role === null) return entry.roles.includes('anonymous');
  if (!roles.includes(role)) return false;
  return entry.roles.includes('authenticated') || entry.roles.includes(role);
}

export const can = (role: Role | null, action: string) => allows(actions[action], role);
export const canVisit = (route: string, role: Role | null) => allows(routes[route], role);

/** The policy route a path belongs to: "/notes/42" matches "/notes/:id"; exact routes win. */
export function matchRoute(path: string): string | null {
  const clean = path.split(/[?#]/)[0].replace(/\/+$/, '') || '/';
  if (routes[clean]) return clean;
  const parts = clean.split('/');
  const hit = Object.keys(routes).find((route) => {
    const want = route.split('/');
    return want.length === parts.length && want.every((p, i) => p === parts[i] || (p.startsWith(':') && parts[i] !== ''));
  });
  return hit ?? null;
}

/** The menu for a role: the nav list of product.json, minus what the role may not open. */
export function navFor(role: Role): NavItem[] {
  return nav.filter((item) => canVisit(item.to, role));
}
