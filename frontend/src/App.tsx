import type { ReactNode } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './auth/AuthContext';
import { RequireRole } from './auth/RequireRole';
import { AppShell } from './components/AppShell';
import { ErrorBoundary } from './components/ErrorBoundary';
import { MotionRoot } from './components/motion';
import { OrgChangedNotice } from './components/OrgChangedNotice';
import { PublicLayout } from './components/PublicLayout';
import { WakeNotice } from './components/WakeNotice';
import { useAppearanceSync } from './lib/appearance';
import { lazyPage } from './lib/lazyPage';
import { featureOn } from './lib/product';
import { useRouteScroll } from './lib/routeScroll';

const HomePage = lazyPage(() => import('./pages/public/HomePage').then((m) => m.HomePage));
const LoginPage = lazyPage(() => import('./pages/public/LoginPage').then((m) => m.LoginPage));
const RegisterPage = lazyPage(() => import('./pages/public/RegisterPage').then((m) => m.RegisterPage));
const ForgotPasswordPage = lazyPage(() => import('./pages/public/ForgotPasswordPage').then((m) => m.ForgotPasswordPage));
const ResetPasswordPage = lazyPage(() => import('./pages/public/ResetPasswordPage').then((m) => m.ResetPasswordPage));
const InvitePage = lazyPage(() => import('./pages/public/InvitePage').then((m) => m.InvitePage));
const ForRecruitersPage = lazyPage(() => import('./pages/public/ForRecruitersPage').then((m) => m.ForRecruitersPage));
const TermsPage = lazyPage(() => import('./pages/public/LegalPages').then((m) => m.TermsPage));
const PrivacyPage = lazyPage(() => import('./pages/public/LegalPages').then((m) => m.PrivacyPage));
const NotFoundPage = lazyPage(() => import('./pages/public/NotFoundPage').then((m) => m.NotFoundPage));

const DashboardPage = lazyPage(() => import('./pages/app/DashboardPage').then((m) => m.DashboardPage));
const NotesPage = lazyPage(() => import('./pages/app/NotesPage').then((m) => m.NotesPage));
const MembersPage = lazyPage(() => import('./pages/app/MembersPage').then((m) => m.MembersPage));
const AuditPage = lazyPage(() => import('./pages/app/AuditPage').then((m) => m.AuditPage));
const EmailLogPage = lazyPage(() => import('./pages/app/EmailLogPage').then((m) => m.EmailLogPage));
const NotificationsPage = lazyPage(() => import('./pages/app/NotificationsPage').then((m) => m.NotificationsPage));
const ProfilePage = lazyPage(() => import('./pages/app/ProfilePage').then((m) => m.ProfilePage));
const OrganisationPage = lazyPage(() => import('./pages/settings/OrganisationPage').then((m) => m.OrganisationPage));
const AiSettingsPage = lazyPage(() => import('./pages/settings/AiSettingsPage').then((m) => m.AiSettingsPage));

/** Signed-in pages. Each path is also a line under "routes" in shared/policy.json (who may open it). */
// eslint-disable-next-line react-refresh/only-export-components -- read by the tests
export const APP_PAGES: { path: string; page: ReactNode }[] = [
  { path: '/dashboard', page: <DashboardPage /> },
  { path: '/notes', page: <NotesPage /> },
  { path: '/members', page: <MembersPage /> },
  { path: '/settings/organisation', page: <OrganisationPage /> },
  { path: '/settings/ai', page: <AiSettingsPage /> },
  { path: '/audit', page: <AuditPage /> },
  { path: '/email-log', page: <EmailLogPage /> },
  { path: '/notifications', page: <NotificationsPage /> },
  { path: '/profile', page: <ProfilePage /> },
];

export function AppRoutes() {
  const { user } = useAuth();
  useAppearanceSync(user?.id);
  useRouteScroll();
  return (
    <ErrorBoundary>
      <MotionRoot>
        <div className="backdrop" aria-hidden="true" />
        <WakeNotice />
        <OrgChangedNotice />
        <Routes>
          <Route element={<PublicLayout />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={featureOn('registration') ? <RegisterPage /> : <Navigate to="/login" replace />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />
            <Route path="/invite" element={<InvitePage />} />
            {featureOn('recruitersPage') && <Route path="/for-recruiters" element={<ForRecruitersPage />} />}
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
          <Route element={<AppShell />}>
            {APP_PAGES.map(({ path, page }) => (
              <Route key={path} path={path} element={<RequireRole route={path}>{page}</RequireRole>} />
            ))}
          </Route>
        </Routes>
      </MotionRoot>
    </ErrorBoundary>
  );
}
