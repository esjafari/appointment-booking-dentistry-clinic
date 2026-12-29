"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { apiGet, apiPost, clearTokens, getAccessToken, getRefreshToken, setTokens } from "./api";
import type { User } from "./types";

interface RegisterData {
  email: string;
  full_name: string;
  phone?: string;
  password: string;
}

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (data: RegisterData) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    if (!getAccessToken()) {
      setUser(null);
      return;
    }
    try {
      const me = await apiGet<User>("/auth/me/");
      setUser(me);
    } catch {
      clearTokens();
      setUser(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await refreshUser();
      setLoading(false);
    })();
  }, [refreshUser]);

  const login = useCallback(async (email: string, password: string) => {
    const tokens = await apiPost<{ access: string; refresh: string }>(
      "/auth/login/",
      { email, password },
      false
    );
    setTokens(tokens.access, tokens.refresh);
    const me = await apiGet<User>("/auth/me/");
    setUser(me);
  }, []);

  const register = useCallback(
    async (data: RegisterData) => {
      await apiPost(
        "/auth/register/",
        { ...data, phone: data.phone ?? "" },
        false
      );
      await login(data.email, data.password);
    },
    [login]
  );

  const logout = useCallback(async () => {
    const refresh = getRefreshToken();
    try {
      if (refresh) await apiPost("/auth/logout/", { refresh });
    } catch {
      // Ignore logout errors; always clear the local session.
    }
    clearTokens();
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
