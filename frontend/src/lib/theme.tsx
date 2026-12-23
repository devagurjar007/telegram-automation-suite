"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest, setCsrfToken } from "./api";

export type Theme = "light" | "dark";
export type Lang = "en" | "hi";

export interface StaffUser {
  id: number;
  email: string;
  display_name: string;
  telegram_user_id: number | null;
  role_slug: string;
  role_name: string;
  is_owner: boolean;
  is_active: boolean;
  totp_enabled: boolean;
  permissions: string[];
  last_login_at: string | null;
  created_at: string;
}

interface AppContextValue {
  theme: Theme;
  toggleTheme: () => void;
  lang: Lang;
  toggleLang: () => void;
  user: StaffUser | null;
  authLoading: boolean;
  refreshAuth: () => Promise<StaffUser | null>;
  logout: () => Promise<void>;
  setSessionUser: (u: StaffUser | null, csrf?: string) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<Theme>("light");
  const [lang, setLang] = useState<Lang>("en");
  const [user, setUser] = useState<StaffUser | null>(null);
  const [authLoading, setAuthLoading] = useState(true);

  useEffect(() => {
    const savedTheme = (localStorage.getItem("tg_theme") as Theme | null) || "light";
    const savedLang = (localStorage.getItem("tg_lang") as Lang | null) || "en";
    setTheme(savedTheme);
    setLang(savedLang);
    document.documentElement.setAttribute("data-theme", savedTheme);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next: Theme = prev === "light" ? "dark" : "light";
      localStorage.setItem("tg_theme", next);
      document.documentElement.setAttribute("data-theme", next);
      return next;
    });
  }, []);

  const toggleLang = useCallback(() => {
    setLang((prev) => {
      const next: Lang = prev === "en" ? "hi" : "en";
      localStorage.setItem("tg_lang", next);
      return next;
    });
  }, []);

  const setSessionUser = useCallback((u: StaffUser | null, csrf?: string) => {
    setUser(u);
    if (csrf !== undefined) setCsrfToken(csrf);
  }, []);

  const refreshAuth = useCallback(async () => {
    setAuthLoading(true);
    try {
      const data = await apiRequest<{ user: StaffUser; csrf_token: string }>("/auth/me");
      setUser(data.user);
      if (data.csrf_token) setCsrfToken(data.csrf_token);
      return data.user;
    } catch {
      setUser(null);
      return null;
    } finally {
      setAuthLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // clear client state regardless
    }
    setUser(null);
    setCsrfToken("");
  }, []);

  useEffect(() => {
    void refreshAuth();
  }, [refreshAuth]);

  return (
    <AppContext.Provider
      value={{
        theme,
        toggleTheme,
        lang,
        toggleLang,
        user,
        authLoading,
        refreshAuth,
        logout,
        setSessionUser,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProvider");
  return ctx;
}
