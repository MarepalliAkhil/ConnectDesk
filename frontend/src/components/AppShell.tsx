import { Suspense, useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { useMediaQuery } from '@/lib/hooks';
import { useLiveInvalidation } from '@/lib/live';
import { can, navFor } from '@/lib/policy';
import { brand, readFlag, writeFlag, type NavItem } from '@/lib/product';
import type { User } from '@/lib/types';
import { Assistant } from './Assistant';
import { AvailabilityToggle } from './AvailabilityToggle';
import { Softphone } from './calls/Softphone';
import { BrandMark } from './BrandMark';
import { Icon } from './Icon';
import { LiveToasts } from './LiveToasts';
import { useMobileMenu } from '@/lib/mobileMenu';
import { MenuPanel, MenuToggle, PhoneMenuLinks } from './MobileMenu';
import { ModalPanel, PageTransition } from './motion';
import { NotificationBell } from './NotificationBell';
import { ProfileMenu } from './ProfileMenu';
import { PageLoader } from './ui';

const COLLAPSED = 'sidebar-collapsed';

/** The menu item that best matches the current path (longest prefix), for the top bar title. */
function currentItem(items: NavItem[], pathname: string) {
  return [...items]
    .filter((item) => pathname === item.to || pathname.startsWith(`${item.to}/`))
    .sort((a, b) => b.to.length - a.to.length)[0];
}

function Sidebar({ user, collapsed = false, onToggle }: { user: User; collapsed?: boolean; onToggle?: () => void }) {
  const items = navFor(user.role);
  const fade = `transition-opacity duration-200 ${collapsed ? 'opacity-0' : 'opacity-100'}`;
  return (
    <div className="flex h-full flex-col">
      <Link to="/" className="mb-8 rounded-lg px-1.5" aria-label={`${brand.name} home page`}>
        <span className="inline-flex whitespace-nowrap">
          <BrandMark />
        </span>
      </Link>
      <nav aria-label="Main">
        <ul className="flex flex-col gap-1">
          {items.map((item) => (
            <li key={item.to}>
              <NavLink to={item.to} title={collapsed ? item.label : undefined} className="nav-item group">
                {({ isActive }) => (
                  <>
                    <span
                      aria-hidden="true"
                      className={`absolute bottom-2 left-0 top-2 w-1 rounded-full ${isActive ? 'bg-highlight' : 'bg-transparent'}`}
                    />
                    <Icon name={item.icon} className="h-5 w-5 shrink-0" />
                    <span className={fade}>{item.label}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="mt-auto flex flex-col gap-2">
        <p
          className={`glass-subtle truncate rounded-xl p-3 text-xs leading-relaxed text-ink-soft ${fade}`}
          aria-hidden={collapsed || undefined}
        >
          <span className="block truncate font-semibold text-ink">{user.org.name}</span>
          {user.role_label}
        </p>
        {onToggle && (
          <button type="button" onClick={onToggle} aria-pressed={collapsed} className="nav-item press">
            <Icon name={collapsed ? 'chevronRight' : 'chevronLeft'} className="h-5 w-5 shrink-0" />
            <span className={fade}>Collapse menu</span>
          </button>
        )}
      </div>
    </div>
  );
}

/** Jump to any page in your menu by name (no server search: just your own menu). */
function PageSearch({ items }: { items: NavItem[] }) {
  const navigate = useNavigate();
  const listId = useId();
  const [value, setValue] = useState('');
  const [miss, setMiss] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const q = value.trim().toLowerCase();
    const hit = items.find((i) => i.label.toLowerCase() === q) ?? items.find((i) => i.label.toLowerCase().includes(q));
    if (q && hit) {
      setValue('');
      setMiss(false);
      navigate(hit.to);
    } else setMiss(Boolean(q));
  };
  return (
    <form role="search" onSubmit={submit} className="relative hidden w-full max-w-xs md:block">
      <label htmlFor={`${listId}-q`} className="sr-only">
        Go to a page
      </label>
      <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
      <input
        id={`${listId}-q`}
        list={listId}
        value={value}
        onChange={(e) => {
          setValue(e.target.value);
          setMiss(false);
        }}
        placeholder="Go to a page…"
        autoComplete="off"
        aria-invalid={miss || undefined}
        aria-describedby={miss ? `${listId}-miss` : undefined}
        className="field-glass min-h-10 w-full rounded-full border pl-9 pr-3 text-sm text-ink placeholder:text-muted focus:border-primary focus:bg-surface focus:outline-none focus:ring-2 focus:ring-primary/30"
      />
      <datalist id={listId}>
        {items.map((i) => (
          <option key={i.to} value={i.label} />
        ))}
      </datalist>
      {miss && (
        <p
          id={`${listId}-miss`}
          role="status"
          className="glass-strong absolute left-0 top-full mt-1 rounded-lg px-3 py-1.5 text-xs text-ink"
        >
          No page called “{value}” in your menu.
        </p>
      )}
    </form>
  );
}

/** One layout for every signed-in role: glass sidebar (collapsible), glass top bar. */
export function AppShell() {
  const { user, loading, signedOut, expired } = useAuth();
  useLiveInvalidation(Boolean(user));
  const isDesktop = useMediaQuery('(min-width: 1024px)');
  // Phones (below 768 px): a one-line bar with the menu toggle on the right and a drop-down menu.
  const isPhone = !useMediaQuery('(min-width: 768px)');
  const menu = useMobileMenu();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => readFlag(COLLAPSED));
  const location = useLocation();
  const closeRef = useRef<HTMLButtonElement>(null);
  const openRef = useRef<HTMLButtonElement>(null);

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (isDesktop || isPhone) setOpen(false);
  }, [isDesktop, isPhone]);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        openRef.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);

  const toggleCollapsed = () =>
    setCollapsed((value) => {
      writeFlag(COLLAPSED, !value);
      return !value;
    });

  if (loading)
    return (
      <div className="min-h-dvh px-4 pt-10">
        <div className="mx-auto max-w-6xl">
          <PageLoader />
        </div>
      </div>
    );
  if (!user) {
    const to = signedOut
      ? '/login'
      : `/login?next=${encodeURIComponent(location.pathname + location.search)}${expired ? '&expired=1' : ''}`;
    return <Navigate to={to} replace />;
  }

  const items = navFor(user.role);
  const title = currentItem(items, location.pathname)?.label;
  const slim = isDesktop && collapsed;

  return (
    <div className="min-h-dvh">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <LiveToasts />
      {isDesktop && (
        <aside className={`glass-panel blurred fixed bottom-3 left-3 top-3 z-30 overflow-hidden ${slim ? 'w-[4.5rem]' : 'w-64'}`}>
          <div className="relative h-full overflow-y-auto overflow-x-hidden p-3 pt-5">
            <Sidebar user={user} collapsed={slim} onToggle={toggleCollapsed} />
          </div>
        </aside>
      )}
      {!isDesktop && !isPhone && open && (
        <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Main menu" id="mobile-nav">
          <div className="absolute inset-0 bg-night/60" aria-hidden="true" onClick={() => setOpen(false)} />
          <div className="relative h-full w-72 max-w-[85vw] p-3">
            <ModalPanel from="bottom">
              <div className="glass-strong rounded-xl2 relative h-[calc(100dvh-1.5rem)] overflow-y-auto p-4 pt-5 shadow-lift">
                <button
                  ref={closeRef}
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close menu"
                  className="icon-btn absolute right-3 top-3"
                >
                  <Icon name="close" />
                </button>
                <Sidebar user={user} />
              </div>
            </ModalPanel>
          </div>
        </div>
      )}
      <div className={isDesktop ? (slim ? 'pl-[5.25rem]' : 'pl-[17.5rem]') : ''}>
        <div className="nav-veil" aria-hidden="true" data-testid="nav-veil" />
        <header
          className={`glass-panel blurred sticky top-3 mx-3 mt-3 flex items-center gap-2 px-3 py-2 sm:px-4 lg:mr-3 max-md:h-[var(--nav-h)] max-md:gap-1 max-md:py-0 ${
            menu.open ? 'z-[41]' : 'z-20'
          }`}
          data-testid="site-bar"
        >
          {isPhone && (
            <Link to="/" className="min-w-0 shrink-0 rounded-lg" aria-label={`${brand.name} home page`}>
              <BrandMark />
            </Link>
          )}
          {!isDesktop && !isPhone && (
            <>
              <button
                ref={openRef}
                type="button"
                aria-label="Open menu"
                aria-expanded={open}
                aria-controls={open ? 'mobile-nav' : undefined}
                onClick={() => setOpen(true)}
                className="icon-btn"
              >
                <Icon name="menu" />
              </button>
              <Link to="/" className="rounded-lg" aria-label={`${brand.name} home page`}>
                <BrandMark />
              </Link>
            </>
          )}
          {/* Drawn by CSS from data-title: the page's own h1 names the page for screen readers and tests. */}
          {isDesktop && title && (
            <p
              aria-hidden="true"
              data-title={title}
              className="truncate font-display text-base font-semibold text-ink before:content-[attr(data-title)]"
            />
          )}
          <div className="ml-auto flex min-w-0 items-center justify-end gap-2">
            <PageSearch items={items} />
            {!isPhone && <AvailabilityToggle />}
            <NotificationBell />
            <span className="inline-flex max-[359px]:hidden">
              <ProfileMenu />
            </span>
            {isPhone && <MenuToggle open={menu.open} onToggle={() => menu.setOpen((v) => !v)} toggleRef={menu.toggleRef} />}
          </div>
        </header>
        {isPhone && (
          <MenuPanel open={menu.open} label="Main menu" panelRef={menu.panelRef} onClose={menu.close}>
            <PhoneMenuLinks site={false} onNavigate={() => menu.close(false)} />
          </MenuPanel>
        )}
        <main
          id="main"
          tabIndex={-1}
          className="mx-auto w-full max-w-6xl px-4 pb-24 pt-6 focus:outline-none sm:px-6 lg:px-10 lg:pb-24 lg:pt-10"
        >
          <PageTransition id={location.pathname}>
            <Suspense fallback={<PageLoader />}>
              <Outlet />
            </Suspense>
          </PageTransition>
        </main>
      </div>
      {can(user.role, 'phone.use') && <Softphone />}
      {can(user.role, 'ai.chat') && <Assistant />}
    </div>
  );
}
