import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { PageLoader } from '@/components/ui';
import { canVisit } from '@/lib/policy';
import { useAuth } from './AuthContext';

/** Route guard driven by shared/policy.json "routes". The API enforces the same rules. */
export function RequireRole({ route, children }: { route: string; children: ReactNode }) {
  const { user, loading, signedOut, expired } = useAuth();
  const location = useLocation();
  if (loading) return <PageLoader />;
  if (!user) {
    const next = encodeURIComponent(location.pathname + location.search);
    if (signedOut) return <Navigate to="/login" replace />;
    return <Navigate to={`/login?next=${next}${expired ? '&expired=1' : ''}`} replace />;
  }
  if (!canVisit(route, user.role)) return <Navigate to={user.dashboard} replace />;
  return <>{children}</>;
}
