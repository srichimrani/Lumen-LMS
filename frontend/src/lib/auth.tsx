import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler } from "./api";
import type { Role, User } from "./types";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthValue {
  user: User | null;
  status: Status;
  sessionExpired: boolean;
  login: (email: string, password: string, portal?: Role) => Promise<User>;
  register: (b: { full_name: string; email: string; password: string; confirm_password: string }) => Promise<User>;
  registerTeacher: (b: { full_name: string; email: string; password: string; confirm_password: string; department: string | null }) => Promise<User>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUserState] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [sessionExpired, setSessionExpired] = useState(false);

  useEffect(() => {
    api.auth
      .me()
      .then((u) => {
        setUserState(u);
        setStatus("authenticated");
      })
      .catch(() => setStatus("anonymous"));
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUserState(null);
      setStatus("anonymous");
      setSessionExpired(true);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = useCallback(async (email: string, password: string, portal?: Role) => {
    const u = await api.auth.login(email, password, portal);
    setUserState(u);
    setStatus("authenticated");
    setSessionExpired(false);
    return u;
  }, []);

  const register = useCallback(async (b: Parameters<AuthValue["register"]>[0]) => {
    const u = await api.auth.register(b);
    setUserState(u);
    setStatus("authenticated");
    setSessionExpired(false);
    return u;
  }, []);

  const registerTeacher = useCallback(async (b: Parameters<AuthValue["registerTeacher"]>[0]) => {
    const u = await api.auth.registerTeacher(b);
    setUserState(u);
    setStatus("authenticated");
    setSessionExpired(false);
    return u;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.auth.logout();
    } finally {
      setUserState(null);
      setStatus("anonymous");
      setSessionExpired(false);
    }
  }, []);

  const value = useMemo(
    () => ({ user, status, sessionExpired, login, register, registerTeacher, logout, setUser: setUserState }),
    [user, status, sessionExpired, login, register, registerTeacher, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export const homeFor = (u: User | null) => (u?.role === "teacher" ? "/teacher" : "/student");

export const loginPathFor = (role: Role | undefined | null) => (role === "teacher" ? "/teacher/login" : "/login");
