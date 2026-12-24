import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { initials } from '@/lib/format';
import { brand } from '@/lib/product';
import type { OrgSummary } from '@/lib/types';
import { Icon } from './Icon';

/** The person's other organisations. Switching loads the app again, so nothing of the old one stays. */
function OrgChoices() {
  const orgs = useQuery({ queryKey: ['orgs'], queryFn: () => api<{ results: OrgSummary[] }>('/org') });
  const go = useMutation({
    mutationFn: (org: string) => api('/org/switch', { method: 'POST', body: { org } }),
    onSuccess: () => window.location.assign(brand.home),
  });
  return (
    <div role="group" aria-label="Switch organisation" className="mb-1 border-b border-ink/10 pb-1">
      {orgs.data?.results.map((o) => (
        <button
          key={o.id}
          role="menuitem"
          type="button"
          disabled={o.current || go.isPending}
          onClick={() => go.mutate(o.id)}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm text-ink hover:bg-primary-soft focus:bg-primary-soft focus:outline-none"
        >
          <Icon name={o.current ? 'check' : 'building'} className="h-4 w-4 shrink-0" />
          <span className="min-w-0">
            <span className="block truncate">{o.name}</span>
            <span className="block text-xs text-muted">{o.current ? `Working here as ${o.role_label}` : o.role_label}</span>
          </span>
        </button>
      ))}
    </div>
  );
}

/** Account menu: switch organisation (when there is more than one), Profile and Log out. */
export function ProfileMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const first = menuRef.current?.querySelector<HTMLElement>('[role="menuitem"]');
    first?.focus();
    const onPointer = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node) && !buttonRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointer);
    return () => document.removeEventListener('mousedown', onPointer);
  }, [open]);

  if (!user) return null;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) buttonRef.current?.focus();
  };

  const onMenuKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
    const index = items.indexOf(document.activeElement as HTMLElement);
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const step = event.key === 'ArrowDown' ? 1 : -1;
      items[(index + step + items.length) % items.length]?.focus();
    } else if (event.key === 'Tab') {
      setOpen(false);
    }
  };

  const onLogout = async () => {
    setOpen(false);
    await logout(); // AppShell sees the signed-out state and redirects to /login
  };

  return (
    <div className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((v) => !v)}
        className="glass-pill flex min-h-11 items-center gap-2 rounded-full py-1 pl-1 pr-3 text-sm font-medium text-ink hover:border-primary"
      >
        <span
          className="flex h-8 w-8 items-center justify-center rounded-full bg-ink text-xs font-semibold text-surface"
          aria-hidden="true"
        >
          {initials(user.full_name)}
        </span>
        <span className="hidden whitespace-nowrap sm:inline">{user.full_name}</span>
        <span className="sr-only">Account menu for {user.full_name}</span>
      </button>
      {open && (
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label="Account"
          onKeyDown={onMenuKey}
          className="glass-strong absolute right-0 z-50 mt-2 w-60 overflow-hidden rounded-xl p-1 shadow-lift"
        >
          {user.org_count > 1 && <OrgChoices />}
          <Link
            role="menuitem"
            to="/profile"
            onClick={() => close(false)}
            className="flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm text-ink hover:bg-primary-soft focus:bg-primary-soft focus:outline-none"
          >
            <Icon name="user" className="h-4 w-4" /> Profile
          </Link>
          <button
            role="menuitem"
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm text-ink hover:bg-primary-soft focus:bg-primary-soft focus:outline-none"
          >
            <Icon name="logout" className="h-4 w-4" /> Log out
          </button>
        </div>
      )}
    </div>
  );
}
