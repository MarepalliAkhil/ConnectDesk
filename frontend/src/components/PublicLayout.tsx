import { Suspense } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { useMobileMenu } from '@/lib/mobileMenu';
import { brand, featureOn } from '@/lib/product';
import { BrandMark } from './BrandMark';
import { MenuPanel, MenuToggle, PhoneMenuLinks } from './MobileMenu';
import { PageTransition } from './motion';
import { buttonClass, PageLoader } from './ui';

const link = 'inline-flex min-h-11 items-center whitespace-nowrap rounded-xl px-3 text-sm font-semibold text-ink-soft hover:text-ink';

/** The frame of the public pages: a floating top bar (a menu on phones), the page and a footer. */
export function PublicLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const menu = useMobileMenu();
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <div className="nav-veil" aria-hidden="true" />
      <header className={`glass-panel blurred sticky top-3 mx-3 mt-3 ${menu.open ? 'z-[41]' : 'z-20'}`}>
        <div className="mx-auto flex h-[var(--nav-h)] w-full max-w-6xl items-center gap-3 px-3 md:px-6">
          <Link to="/" className="shrink-0 rounded-lg" aria-label={`${brand.name} home page`}>
            <BrandMark />
          </Link>
          <div className="ml-auto flex shrink-0 items-center gap-1 md:hidden">
            {!user && (
              <Link to="/login" className={link}>
                Sign in
              </Link>
            )}
            <MenuToggle open={menu.open} onToggle={() => menu.setOpen((v) => !v)} toggleRef={menu.toggleRef} />
          </div>
          <nav aria-label="Site" className="ml-auto hidden items-center gap-1 md:flex">
            {featureOn('recruitersPage') && (
              <NavLink to="/for-recruiters" className={({ isActive }) => `${link} ${isActive ? '!text-primary-strong' : ''}`}>
                For recruiters
              </NavLink>
            )}
            {user ? (
              <Link to={user.dashboard} className={buttonClass('primary')}>
                Dashboard
              </Link>
            ) : (
              <>
                <Link to="/login" className={link}>
                  Sign in
                </Link>
                {featureOn('registration') && (
                  <Link to="/register" className={buttonClass('primary')}>
                    Create account
                  </Link>
                )}
              </>
            )}
          </nav>
        </div>
      </header>
      <MenuPanel open={menu.open} label="Menu" panelRef={menu.panelRef} onClose={menu.close}>
        <PhoneMenuLinks onNavigate={() => menu.close(false)} />
      </MenuPanel>
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto min-h-[100svh] w-full max-w-6xl flex-1 px-4 py-8 focus:outline-none sm:px-6 lg:py-12"
      >
        <PageTransition id={pathname}>
          <Suspense fallback={<PageLoader />}>
            <Outlet />
          </Suspense>
        </PageTransition>
      </main>
      <footer className="glass-panel mx-3 mb-3">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm text-muted sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p>
            {brand.name} · {brand.tagline}
          </p>
          <nav aria-label="Legal" className="flex gap-4">
            <Link to="/terms" className="font-semibold text-primary-strong underline">
              Terms
            </Link>
            <Link to="/privacy" className="font-semibold text-primary-strong underline">
              Privacy
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
