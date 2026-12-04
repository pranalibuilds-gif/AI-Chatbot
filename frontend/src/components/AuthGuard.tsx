"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import SetupNotice from "@/components/SetupNotice";
import { getSupabaseClient } from "@/lib/supabase";

export interface AuthUser {
  id: string;
  email: string | null;
}

const AuthUserContext = createContext<AuthUser | null>(null);

export function useAuthUser(): AuthUser {
  const user = useContext(AuthUserContext);
  if (!user) throw new Error("useAuthUser must be used inside AuthGuard.");
  return user;
}

export default function AuthGuard({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const supabase = getSupabaseClient();

  useEffect(() => {
    if (!supabase) return;

    let active = true;
    const checkSession = async () => {
      const { data, error: sessionError } = await supabase.auth.getSession();
      if (!active) return;
      if (sessionError) {
        setError(sessionError.message);
        setStatus("error");
        return;
      }
      if (!data.session) {
        router.replace("/login");
        return;
      }
      setUser({ id: data.session.user.id, email: data.session.user.email ?? null });
      setStatus("ready");
    };

    void checkSession();
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!active) return;
      if (!session) {
        setUser(null);
        router.replace("/login");
        return;
      }
      setUser({ id: session.user.id, email: session.user.email ?? null });
      setStatus("ready");
    });
    const handleUnauthorized = () => router.replace("/login");
    window.addEventListener("ai-chat:unauthorized", handleUnauthorized);

    return () => {
      active = false;
      subscription.unsubscribe();
      window.removeEventListener("ai-chat:unauthorized", handleUnauthorized);
    };
  }, [router, supabase]);

  if (!supabase) {
    return (
      <main className="setup-page">
        <SetupNotice />
      </main>
    );
  }
  if (status === "error") {
    return (
      <main className="setup-page">
        <div className="setup-notice" role="alert">
          <strong>Could not verify your session</strong>
          <p>{error}</p>
        </div>
      </main>
    );
  }
  if (status !== "ready" || !user) {
    return (
      <main className="loading-page" aria-label="Loading workspace">
        <span className="loading-spinner" />
        <span>Opening your workspace…</span>
      </main>
    );
  }

  return <AuthUserContext.Provider value={user}>{children}</AuthUserContext.Provider>;
}
