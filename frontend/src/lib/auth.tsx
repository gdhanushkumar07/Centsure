import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api, getStoredToken, setStoredToken } from "../api/client";
import type { Persona } from "../api/client";

interface AuthState {
  persona: Persona | null;
  personas: Persona[];
  ready: boolean;
  error: string | null;
  switchPersona: (personaId: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [persona, setPersona] = useState<Persona | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loginAs = useCallback(
    async (personaId: string, list: Persona[]) => {
      const res = await api.login(personaId);
      setStoredToken(res.token);
      const found =
        list.find((p) => p.persona_id === personaId) || {
          persona_id: res.persona_id,
          display_name: res.display_name,
          family_id: "",
          member_id: res.member_id,
          role: res.role,
        };
      setPersona(found);
      window.localStorage.setItem("centsure_persona_id", personaId);
      await queryClient.invalidateQueries();
    },
    [queryClient],
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    window.localStorage.removeItem("centsure_persona_id");
    setPersona(null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const { personas: list } = await api.personas();
        if (!active) return;
        setPersonas(list);
        const savedId = window.localStorage.getItem("centsure_persona_id");
        const existingToken = getStoredToken();
        if (existingToken && savedId) {
          const found = list.find((p) => p.persona_id === savedId);
          if (found) setPersona(found);
        }
        setError(null);
      } catch (e) {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Could not connect to Centsure API.");
      } finally {
        if (active) setReady(true);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const switchPersona = useCallback(
    async (personaId: string) => {
      setError(null);
      await loginAs(personaId, personas);
    },
    [loginAs, personas],
  );

  return (
    <AuthContext.Provider value={{ persona, personas, ready, error, switchPersona, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
