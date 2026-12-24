import { type ReactNode, type RefObject } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { navFor } from '@/lib/policy';
import { featureOn } from '@/lib/product';
import { MENU_ID, menuRowClass } from '@/lib/mobileMenu';
import { Icon } from './Icon';
import { buttonClass } from './ui';

/** The 44 x 44 hamburger; it turns into an X while the menu is open. */
export function MenuToggle({
  open,
  onToggle,
  toggleRef,
  controls = MENU_ID,
}: {
  open: boolean;
  onToggle: () => void;
  toggleRef: RefObject<HTMLButtonElement>;
  controls?: string;
}) {
  return (
    <button
      ref={toggleRef}
      type="button"
      aria-label={open ? 'Close menu' : 'Open menu'}
      aria-expanded={open}
      aria-controls={open ? controls : undefined}
      onClick={onToggle}
      data-testid="menu-toggle"
      className="icon-btn h-11 w-11 shrink-0"
    >
      <Icon name={open ? 'close' : 'menu'} />
    </button>
  );
}

/**
 * The glass drop-down under the floating bar, with a dimmed page behind it (a tap there closes it). Sized
 * to the screen and scrolls inside when a role has many pages.
 */
export function MenuPanel({
  open,
  label,
  panelRef,
  id = MENU_ID,
  onClose,
  children,
}: {
  open: boolean;
  label: string;
  panelRef: RefObject<HTMLDivElement>;
  id?: string;
  onClose: (refocus: boolean) => void;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <>
      <div className="menu-scrim fixed inset-0 z-30 bg-night/40 md:hidden" aria-hidden="true" onClick={() => onClose(true)} />
      <div
        ref={panelRef}
        id={id}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        data-testid="mobile-menu"
        className="menu-panel glass-strong fixed inset-x-3 z-40 overflow-y-auto overscroll-contain rounded-xl2 p-3 shadow-lift motion-safe:animate-[menu_160ms_ease-out] md:hidden"
      >
        {children}
      </div>
    </>
  );
}

/**
 * Every link of the phone menu: the site links, then sign in and Create account for visitors, or the
 * dashboard, the role's own pages, Profile and Log out for signed-in people.
 */
export function PhoneMenuLinks({ onNavigate, site = true }: { onNavigate: () => void; site?: boolean }) {
  const { user, logout } = useAuth();
  const items = user ? navFor(user.role) : [];
  const row = ({ isActive }: { isActive: boolean }) => menuRowClass(isActive);
  return (
    <nav aria-label="Menu">
      <ul className="flex flex-col gap-1">
        {site && featureOn('recruitersPage') && (
          <li>
            <NavLink to="/for-recruiters" onClick={onNavigate} className={row}>
              <Icon name="document" className="h-5 w-5 shrink-0" /> For recruiters
            </NavLink>
          </li>
        )}
        {user ? (
          <>
            {site && (
              <li className="mt-1">
                <Link to={user.dashboard} onClick={onNavigate} className={buttonClass('primary', 'min-h-12 w-full text-base')}>
                  Dashboard
                </Link>
              </li>
            )}
            {items
              .filter((item) => !site || item.to !== user.dashboard)
              .map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end onClick={onNavigate} className={row}>
                    <Icon name={item.icon} className="h-5 w-5 shrink-0" /> {item.label}
                  </NavLink>
                </li>
              ))}
            <li className="mt-1 border-t border-ink/10 pt-1">
              <button
                type="button"
                onClick={() => {
                  onNavigate();
                  void logout();
                }}
                className={`${menuRowClass()} w-full text-left`}
              >
                <Icon name="logout" className="h-5 w-5 shrink-0" /> Log out
              </button>
            </li>
          </>
        ) : (
          <>
            <li>
              <NavLink to="/login" onClick={onNavigate} className={row}>
                <Icon name="user" className="h-5 w-5 shrink-0" /> Sign in
              </NavLink>
            </li>
            {featureOn('registration') && (
              <li className="mt-1">
                <Link to="/register" onClick={onNavigate} className={buttonClass('primary', 'min-h-12 w-full text-base')}>
                  Create account
                </Link>
              </li>
            )}
          </>
        )}
      </ul>
    </nav>
  );
}
