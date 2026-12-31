import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getToken, setToken, setUnauthorizedHandler } from "./api";
import { useI18n, type Lang } from "./i18n";
import type { ContactFields, User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  signIn: (username: string, password: string) => Promise<User>;
  updateProfile: (fields: ContactFields & { username: string }) => Promise<void>;
  updateLanguage: (lang: Lang) => Promise<void>;
  register: (username: string, password: string, language: Lang, contact: ContactFields) => Promise<User>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(Boolean(getToken()));

  const { setLang } = useI18n();
  const applyAccount = useCallback((account: User) => {
    if (account.preferred_language) setLang(account.preferred_language);
    setUser(account);
  }, [setLang]);

  const updateLanguage = useCallback(async (language: Lang) => {
    const token = getToken();
    const account = await api.updateLanguage(language);
    if (token && getToken() === token) applyAccount(account);
  }, [applyAccount]);

  const updateProfile = useCallback(async (fields: ContactFields & {username: string}) => {
    const token = getToken();
    const account = await api.updateProfile(fields);
    if (token && getToken() === token) applyAccount(account);
  }, [applyAccount]);

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    if (!getToken()) return;
    // The role always comes from the server, never from local storage.
    let active = true;
    api.me().then(account => { if (active) applyAccount(account); })
      .catch(() => { if (active) setToken(null); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [applyAccount]);

  const signIn = useCallback(async (username: string, password: string) => {
    const { access_token } = await api.login(username, password);
    setToken(access_token);
    const me = await api.me();
    applyAccount(me);
    return me;
  }, [applyAccount]);

  const register = useCallback(async (username: string, password: string, language: Lang, contact: ContactFields) => {
    await api.register(username, password, language, contact);
    return signIn(username, password);
  }, [signIn]);

  const value = useMemo(() => ({ user, loading, signIn, register, updateLanguage, updateProfile, signOut }), [user, loading, signIn, register, updateLanguage, updateProfile, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export const isStaff = (user: User | null) => user?.role === "officer" || user?.role === "admin";
