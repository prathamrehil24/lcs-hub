import { createContext, useContext, useState, useEffect, useCallback, type ReactNode } from 'react';
import type { AuthUser, LoginResponse, ModuleType } from '../types/api';

const TOKEN_KEY = 'lcs_auth_token';
const USER_KEY  = 'lcs_auth_user';

interface AuthContextValue {
  token: string | null;
  user: AuthUser | null;
  isAdmin: boolean;
  isSuperAdmin: boolean;
  canAccessModule: (module: ModuleType) => boolean;
  login: (response: LoginResponse) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<AuthUser | null>(() => {
    const raw = localStorage.getItem(USER_KEY);
    try { return raw ? JSON.parse(raw) : null; } catch { return null; }
  });

  const login = useCallback((resp: LoginResponse) => {
    const authUser: AuthUser = {
      id: resp.user_id,
      username: resp.username,
      role: resp.role as 'super_admin' | 'admin' | 'user',
      email: null,
      is_active: true,
      created_at: new Date().toISOString(),
      created_by_id: null,
      spend_limit_usd: null,
      module_access: [],
    };
    localStorage.setItem(TOKEN_KEY, resp.access_token);
    localStorage.setItem(USER_KEY, JSON.stringify(authUser));
    setToken(resp.access_token);
    setUser(authUser);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    setToken(null);
    setUser(null);
  }, []);

  // On mount: refresh user profile from backend so role changes (e.g. admin→super_admin
  // migration) are reflected without requiring a manual logout/login.
  useEffect(() => {
    const storedToken = localStorage.getItem(TOKEN_KEY);
    if (!storedToken) return;
    fetch('/api/auth/me', {
      headers: { Authorization: `Bearer ${storedToken}` },
    })
      .then(r => (r.ok ? r.json() : null))
      .then((fresh: AuthUser | null) => {
        if (fresh) {
          setUser(fresh);
          localStorage.setItem(USER_KEY, JSON.stringify(fresh));
        }
      })
      .catch(() => { /* ignore — use cached user */ });
  }, []);
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === TOKEN_KEY) {
        if (!e.newValue) logout();
        else setToken(e.newValue);
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [logout]);

  const isSuperAdmin = user?.role === 'super_admin';
  const isAdmin = user?.role === 'admin' || user?.role === 'super_admin';

  const canAccessModule = useCallback((module: ModuleType): boolean => {
    if (!user) return false;
    if (user.role === 'super_admin') return true;
    return (user.module_access ?? []).includes(module);
  }, [user]);

  return (
    <AuthContext.Provider value={{ token, user, isAdmin, isSuperAdmin, canAccessModule, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
