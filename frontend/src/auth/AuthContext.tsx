import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, forgetSessionHint, getCurrentOrg, maySignedIn, onSessionExpired, setCurrentOrg, tellOrgChanged } from '@/lib/api';
import type { User } from '@/lib/types';

export interface AuthValue {
  user: User | null;
  loading: boolean;
  /** True right after a deliberate logout: send people to plain /login, without a ?next= link. */
  signedOut: boolean;
  /** True when the server ended the session (lost access, password changed, expired). */
  expired?: boolean;
  /** Any endpoint that answers { user } and sets the session: login, register, demo sign-in, invite. */
  signIn: (path: string, body: object) => Promise<User>;
  logout: () => Promise<void>;
}

// eslint-disable-next-line react-refresh/only-export-components -- context shared with tests
export const AuthContext = createContext<AuthValue | null>(null);

async function fetchMe(): Promise<User | null> {
  if (!maySignedIn()) return null;
  try {
    const { user } = await api<{ user: User }>('/auth/me');
    const shown = getCurrentOrg();
    if (shown && shown !== user.org.id) tellOrgChanged();
    else setCurrentOrg(user.org.id);
    return user;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      forgetSessionHint(); // the session ended: do not ask again on every page
      return null;
    }
    throw error;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ['me'], queryFn: fetchMe, staleTime: 60_000, retry: false });
  const [signedOut, setSignedOut] = useState(false);
  const [expired, setExpired] = useState(false);

  const value = useMemo<AuthValue>(() => {
    // Everything cached belongs to the previous session, so it goes. (client.clear() would detach the "me"
    // observer and leave the old person on screen.)
    const start = (user: User | null) => {
      setCurrentOrg(user?.org.id ?? '');
      client.setQueryData(['me'], user);
      client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' });
    };
    return {
      user: me.data ?? null,
      loading: me.isPending,
      signedOut,
      expired,
      async signIn(path, body) {
        const { user } = await api<{ user: User }>(path, { method: 'POST', body });
        setSignedOut(false);
        setExpired(false);
        start(user);
        return user;
      },
      async logout() {
        try {
          await api('/auth/logout', { method: 'POST' });
        } finally {
          forgetSessionHint();
          setSignedOut(true);
          start(null);
        }
      },
    };
  }, [me.data, me.isPending, signedOut, expired, client]);

  // The session ended on the server: sign the UI out (only when someone was signed in), so the route guard
  // shows the sign-in page instead of an error on every page.
  useEffect(
    () =>
      onSessionExpired(() => {
        if (!client.getQueryData(['me'])) return;
        setExpired(true);
        forgetSessionHint();
        setCurrentOrg('');
        client.setQueryData(['me'], null);
        client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' });
      }),
    [client],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components -- hook lives beside its provider
export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}
