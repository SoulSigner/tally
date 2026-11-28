import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { api, setAuthToken, setUnauthorizedHandler } from "../api/client";
import type { UserPayload } from "../api/types";

export const SESSION_EXPIRED_NOTICE = "登录已过期，请重新登录";

interface AuthContextValue {
  token: string | null;
  user: UserPayload | null;
  notice: string | null;
  login: (email: string, password: string, role?: "analyst" | "admin") => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  clearNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserPayload | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    // Only reset on unmount: syncing on every token change would run the
    // effect cleanup (setAuthToken(null)) right before a child's first fetch.
    return () => setAuthToken(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      // Any expired token drops the session; AppShell redirects to /login.
      setAuthToken(null);
      setToken(null);
      setUser(null);
      setNotice(SESSION_EXPIRED_NOTICE);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = useCallback(
    async (email: string, password: string, role?: "analyst" | "admin") => {
      const result = await api.login(email, password, role);
      // Must be synchronous: children fetch in their own effects before ours run.
      setAuthToken(result.access_token);
      setToken(result.access_token);
      setUser(result.user);
      setNotice(null);
    },
    [],
  );

  const register = useCallback(async (email: string, password: string) => {
    const result = await api.register(email, password);
    setAuthToken(result.access_token);
    setToken(result.access_token);
    setUser(result.user);
    setNotice(null);
  }, []);

  const logout = useCallback(async () => {
    try {
      if (token) {
        await api.logout();
      }
    } catch {
      // The token may already be expired; local logout still applies.
    }
    setAuthToken(null);
    setToken(null);
    setUser(null);
    setNotice(null);
  }, [token]);

  const clearNotice = useCallback(() => setNotice(null), []);

  const value = useMemo(
    () => ({ token, user, notice, login, register, logout, clearNotice }),
    [token, user, notice, login, register, logout, clearNotice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
