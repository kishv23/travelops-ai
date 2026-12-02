import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api, ApiError, getToken, setToken } from './api';

export type Principal = {
  org: { id: string; slug: string; name: string; plan: string; plan_name: string };
  user: { id: string | null; email: string | null; full_name: string | null; role: string };
  auth_method: string;
  limits: Record<string, number | null>;
  features: string[];
};

type Ctx = {
  me: Principal | null;
  authRequired: boolean;
  ready: boolean;
  refreshMe: () => Promise<void>;
  theme: 'dark' | 'light';
  toggleTheme: () => void;
  paletteOpen: boolean;
  setPaletteOpen: (b: boolean) => void;
  logout: () => void;
  pendingCount: number;
  setPendingCount: (n: number) => void;
};

const AppCtx = createContext<Ctx>({} as Ctx);
export const useApp = () => useContext(AppCtx);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Principal | null>(null);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => (document.documentElement.getAttribute('data-theme') as 'dark' | 'light') || 'dark');
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [pendingCount, setPendingCount] = useState(0);

  const [authRequired, setAuthRequired] = useState(false);
  const [ready, setReady] = useState(false);

  const refreshMe = useCallback(async () => {
    try {
      const m = await api<Principal>('auth/me');
      setMe(m);
      setAuthRequired(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        if (getToken()) setToken(null);
        setMe(null);
        setAuthRequired(true);
      } else setMe(null);
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    refreshMe();
  }, [refreshMe]);

  const toggleTheme = useCallback(() => {
    setTheme((t) => {
      const n = t === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', n);
      try {
        localStorage.setItem('travelops.theme', n);
      } catch {
        /* ignore */
      }
      return n;
    });
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    refreshMe();
  }, [refreshMe]);

  return (
    <AppCtx.Provider value={{ me, authRequired, ready, refreshMe, theme, toggleTheme, paletteOpen, setPaletteOpen, logout, pendingCount, setPendingCount }}>{children}</AppCtx.Provider>
  );
}
