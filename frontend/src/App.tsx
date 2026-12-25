import { Suspense, type ReactNode } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './auth/AuthContext';
import { RequireRole } from './auth/RequireRole';
import { ErrorBoundary } from './components/ErrorBoundary';
import { MotionRoot } from './components/motion';
import { OrgChangedNotice } from './components/OrgChangedNotice';
import { PublicLayout } from './components/PublicLayout';
import { PageLoader } from './components/ui';
import { WakeNotice } from './components/WakeNotice';
import { useAppearanceSync } from './lib/appearance';
import { lazyPage } from './lib/lazyPage';
import { featureOn } from './lib/product';
import { useRouteScroll } from './lib/routeScroll';

// The signed-in frame (menu, phone, assistant) is its own file too: public pages never download it.
const AppShell = lazyPage(() => import('./components/AppShell').then((m) => m.AppShell));
const HomePage = lazyPage(() => import('./pages/public/HomePage').then((m) => m.HomePage));
const LoginPage = lazyPage(() => import('./pages/public/LoginPage').then((m) => m.LoginPage));
const RegisterPage = lazyPage(() => import('./pages/public/RegisterPage').then((m) => m.RegisterPage));
const ForgotPasswordPage = lazyPage(() => import('./pages/public/ForgotPasswordPage').then((m) => m.ForgotPasswordPage));
const ResetPasswordPage = lazyPage(() => import('./pages/public/ResetPasswordPage').then((m) => m.ResetPasswordPage));
const InvitePage = lazyPage(() => import('./pages/public/InvitePage').then((m) => m.InvitePage));
const ForRecruitersPage = lazyPage(() => import('./pages/public/ForRecruitersPage').then((m) => m.ForRecruitersPage));
const TermsPage = lazyPage(() => import('./pages/public/LegalPages').then((m) => m.TermsPage));
const PrivacyPage = lazyPage(() => import('./pages/public/LegalPages').then((m) => m.PrivacyPage));
const ContactFormPage = lazyPage(() => import('./pages/public/ContactFormPage').then((m) => m.ContactFormPage));
const SurveyPage = lazyPage(() => import('./pages/public/SurveyPage').then((m) => m.SurveyPage));
const WidgetPage = lazyPage(() => import('./pages/public/WidgetPage').then((m) => m.WidgetPage));
const HelpPage = lazyPage(() => import('./pages/public/HelpPage').then((m) => m.HelpPage));
const HelpArticlePage = lazyPage(() => import('./pages/public/HelpPage').then((m) => m.HelpArticlePage));
const NotFoundPage = lazyPage(() => import('./pages/public/NotFoundPage').then((m) => m.NotFoundPage));

const DashboardPage = lazyPage(() => import('./pages/app/DashboardPage').then((m) => m.DashboardPage));
const InboxPage = lazyPage(() => import('./pages/app/InboxPage').then((m) => m.InboxPage));
const TicketsPage = lazyPage(() => import('./pages/app/TicketsPage').then((m) => m.TicketsPage));
const TicketPage = lazyPage(() => import('./pages/app/TicketPage').then((m) => m.TicketPage));
const ContactsPage = lazyPage(() => import('./pages/app/ContactsPage').then((m) => m.ContactsPage));
const ContactPage = lazyPage(() => import('./pages/app/ContactPage').then((m) => m.ContactPage));
const CallsPage = lazyPage(() => import('./pages/app/CallsPage').then((m) => m.CallsPage));
const WallboardPage = lazyPage(() => import('./pages/app/WallboardPage').then((m) => m.WallboardPage));
const CallingPage = lazyPage(() => import('./pages/app/CallingPage').then((m) => m.CallingPage));
const LeadsPage = lazyPage(() => import('./pages/app/LeadsPage').then((m) => m.LeadsPage));
const LeadPage = lazyPage(() => import('./pages/app/LeadPage').then((m) => m.LeadPage));
const CampaignsPage = lazyPage(() => import('./pages/app/CampaignsPage').then((m) => m.CampaignsPage));
const CampaignPage = lazyPage(() => import('./pages/app/CampaignPage').then((m) => m.CampaignPage));
const PerformancePage = lazyPage(() => import('./pages/app/PerformancePage').then((m) => m.PerformancePage));
const CallSettingsPage = lazyPage(() => import('./pages/settings/CallSettingsPage').then((m) => m.CallSettingsPage));
const SalesSettingsPage = lazyPage(() => import('./pages/settings/SalesSettingsPage').then((m) => m.SalesSettingsPage));
const TriagePage = lazyPage(() => import('./pages/app/TriagePage').then((m) => m.TriagePage));
const KnowledgePage = lazyPage(() => import('./pages/app/KnowledgePage').then((m) => m.KnowledgePage));
const ArticlePage = lazyPage(() => import('./pages/app/KnowledgePage').then((m) => m.ArticlePage));
const QualityPage = lazyPage(() => import('./pages/app/QualityPage').then((m) => m.QualityPage));
const ReviewPage = lazyPage(() => import('./pages/app/QualityPage').then((m) => m.ReviewPage));
const InsightsPage = lazyPage(() => import('./pages/app/InsightsPage').then((m) => m.InsightsPage));
const DeskAiSettingsPage = lazyPage(() => import('./pages/settings/DeskAiSettingsPage').then((m) => m.DeskAiSettingsPage));
const NotesPage = lazyPage(() => import('./pages/app/NotesPage').then((m) => m.NotesPage));
const MembersPage = lazyPage(() => import('./pages/app/MembersPage').then((m) => m.MembersPage));
const AuditPage = lazyPage(() => import('./pages/app/AuditPage').then((m) => m.AuditPage));
const EmailLogPage = lazyPage(() => import('./pages/app/EmailLogPage').then((m) => m.EmailLogPage));
const NotificationsPage = lazyPage(() => import('./pages/app/NotificationsPage').then((m) => m.NotificationsPage));
const ProfilePage = lazyPage(() => import('./pages/app/ProfilePage').then((m) => m.ProfilePage));
const OrganisationPage = lazyPage(() => import('./pages/settings/OrganisationPage').then((m) => m.OrganisationPage));
const DeskSettingsPage = lazyPage(() => import('./pages/settings/DeskSettingsPage').then((m) => m.DeskSettingsPage));
const AiSettingsPage = lazyPage(() => import('./pages/settings/AiSettingsPage').then((m) => m.AiSettingsPage));

/** Signed-in pages. Each path is also a line under "routes" in shared/policy.json (who may open it). */
// eslint-disable-next-line react-refresh/only-export-components -- read by the tests
export const APP_PAGES: { path: string; page: ReactNode }[] = [
  { path: '/dashboard', page: <DashboardPage /> },
  { path: '/inbox', page: <InboxPage /> },
  { path: '/inbox/:id', page: <InboxPage /> },
  { path: '/tickets', page: <TicketsPage /> },
  { path: '/tickets/:id', page: <TicketPage /> },
  { path: '/contacts', page: <ContactsPage /> },
  { path: '/contacts/:id', page: <ContactPage /> },
  { path: '/calls', page: <CallsPage /> },
  { path: '/wallboard', page: <WallboardPage /> },
  { path: '/calling', page: <CallingPage /> },
  { path: '/leads', page: <LeadsPage /> },
  { path: '/leads/:id', page: <LeadPage /> },
  { path: '/campaigns', page: <CampaignsPage /> },
  { path: '/campaigns/:id', page: <CampaignPage /> },
  { path: '/performance', page: <PerformancePage /> },
  { path: '/triage', page: <TriagePage /> },
  { path: '/kb', page: <KnowledgePage /> },
  { path: '/kb/:id', page: <ArticlePage /> },
  { path: '/qa', page: <QualityPage /> },
  { path: '/qa/:id', page: <ReviewPage /> },
  { path: '/insights', page: <InsightsPage /> },
  { path: '/settings/ai-desk', page: <DeskAiSettingsPage /> },
  { path: '/settings/calls', page: <CallSettingsPage /> },
  { path: '/settings/sales', page: <SalesSettingsPage /> },
  { path: '/notes', page: <NotesPage /> }, // LaunchPad's example, switched off in shared/product.json
  { path: '/members', page: <MembersPage /> },
  { path: '/settings/desk', page: <DeskSettingsPage /> },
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
            <Route path="/contact" element={<ContactFormPage />} />
            <Route path="/survey" element={<SurveyPage />} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="/help/:slug" element={<HelpArticlePage />} />
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
          {/* No frame of its own: it is shown inside other websites. */}
          <Route
            path="/widget"
            element={
              <Suspense fallback={<PageLoader />}>
                <WidgetPage />
              </Suspense>
            }
          />
          <Route
            element={
              <Suspense fallback={<PageLoader />}>
                <AppShell />
              </Suspense>
            }
          >
            {APP_PAGES.map(({ path, page }) => (
              <Route key={path} path={path} element={<RequireRole route={path}>{page}</RequireRole>} />
            ))}
          </Route>
        </Routes>
      </MotionRoot>
    </ErrorBoundary>
  );
}
