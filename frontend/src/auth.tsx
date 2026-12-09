import { createContext, ReactNode, useContext, useState } from "react";
import { api, AuthUser, setAccessToken } from "./api";

type AuthContextValue = {
  user: AuthUser | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, full_name: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);

  async function login(email: string, password: string) {
    const response = await api.login(email, password);
    setAccessToken(response.access_token);
    setUser(response.user);
  }

  async function register(email: string, password: string, full_name: string) {
    const response = await api.register(email, password, full_name);
    setAccessToken(response.access_token);
    setUser(response.user);
  }

  function logout() {
    setAccessToken(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
