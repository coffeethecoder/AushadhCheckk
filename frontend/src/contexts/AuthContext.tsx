/* eslint-disable react-refresh/only-export-components --
   Provider and its hook belong together; splitting them adds a file per context
   for no benefit. */
import { createContext, useCallback, useContext, useMemo } from 'react';
import type { ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import * as authApi from '../api/auth';
import { ApiError } from '../api/types';
import type { Role, User } from '../api/types';

type Status = 'loading' | 'authenticated' | 'guest';

interface AuthContextValue {
  user: User | null;
  status: Status;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: authApi.RegisterPayload) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const SESSION_KEY = ['auth', 'me'] as const;

/**
 * Tokens are httpOnly cookies (CLAUDE.md §3.1), so the only way to know whether
 * we are signed in is to ask the server. A 401 is the normal guest case, not an
 * error — so it resolves to `null` rather than rejecting.
 */
async function fetchSession(): Promise<User | null> {
  try {
    return await authApi.me();
  } catch (error) {
    if (error instanceof ApiError && (error.isUnauthenticated || error.isOffline)) return null;
    throw error;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();

  const { data, isPending, refetch } = useQuery({
    queryKey: SESSION_KEY,
    queryFn: fetchSession,
    // A failed session check must not retry-storm the API on a cold load.
    retry: false,
    staleTime: Infinity,
  });

  const user = data ?? null;
  const status: Status = isPending ? 'loading' : user ? 'authenticated' : 'guest';

  const login = useCallback(
    async (email: string, password: string) => {
      const signedIn = await authApi.login({ email, password });
      queryClient.setQueryData<User | null>(SESSION_KEY, signedIn);
    },
    [queryClient],
  );

  const register = useCallback(
    async (payload: authApi.RegisterPayload) => {
      const created = await authApi.register(payload);
      queryClient.setQueryData<User | null>(SESSION_KEY, created);
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      // Server-side refresh-token invalidation. Clearing client state is not logout.
      await authApi.logout();
    } finally {
      queryClient.setQueryData<User | null>(SESSION_KEY, null);
      // Drop every cached response — scan history is sensitive (CLAUDE.md §3.9).
      queryClient.clear();
    }
  }, [queryClient]);

  const refresh = useCallback(async () => {
    await refetch();
  }, [refetch]);

  const hasRole = useCallback(
    (...roles: Role[]) => (user ? roles.includes(user.role) : false),
    [user],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      isLoading: status === 'loading',
      login,
      register,
      logout,
      refresh,
      hasRole,
    }),
    [user, status, login, register, logout, refresh, hasRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>');
  return context;
}
