import product from '@shared/product.json';

/** shared/product.json, typed. The backend and the emails read the same file. */
export type IconName =
  | 'home'
  | 'document'
  | 'users'
  | 'building'
  | 'sparkle'
  | 'shield'
  | 'mail'
  | 'bell'
  | 'user'
  | 'chart'
  | 'calendar'
  | 'clipboard'
  | 'layers'
  | 'chat'
  | 'phone'
  | 'wallet';
export interface NavItem {
  to: string;
  label: string;
  icon: IconName;
}
export type Role = string;

export const brand = product;
export const roles: Role[] = product.roles.map((r) => r.key);
export const nav = product.nav as NavItem[];
export const assistantName = product.assistant.name;

export function featureOn(name: string): boolean {
  return (product.features as Record<string, boolean>)[name] === true;
}

/** A browser storage key that belongs to this product (two products on localhost never share one). */
export const storageKey = (name: string) => `${product.slug}-${name}`;

export function readFlag(name: string): boolean {
  try {
    return window.localStorage.getItem(storageKey(name)) === '1';
  } catch {
    return false;
  }
}

export function writeFlag(name: string, on: boolean): void {
  try {
    window.localStorage.setItem(storageKey(name), on ? '1' : '0');
  } catch {
    // storage blocked: the choice lasts until the page is reloaded
  }
}
