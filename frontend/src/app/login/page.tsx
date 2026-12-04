"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ArrowRight, KeyRound, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import SetupNotice from "@/components/SetupNotice";
import { getSupabaseClient } from "@/lib/supabase";

type AuthMode = "sign-in" | "sign-up";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode>("sign-in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const supabase = getSupabaseClient();

  useEffect(() => {
    if (!supabase) return;
    void supabase.auth.getSession().then(({ data, error: sessionError }) => {
      if (sessionError) setError(sessionError.message);
      if (data.session) router.replace("/chat");
    });
  }, [router, supabase]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!supabase) {
      return;
    }

    setBusy(true);
    try {
      if (mode === "sign-in") {
        const { error: authError } = await supabase.auth.signInWithPassword({ email, password });
        if (authError) throw authError;
        router.replace("/chat");
      } else {
        const { data, error: authError } = await supabase.auth.signUp({ email, password });
        if (authError) throw authError;
        if (data.session) {
          router.replace("/chat");
        } else {
          setNotice("Check your inbox to confirm your email, then sign in.");
        }
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Authentication failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <Link className="brand-lockup" href="/" aria-label="Morrow home">
          <span className="brand-mark">
            <Sparkles size={19} />
          </span>
          <span>Morrow</span>
        </Link>
        <p className="eyebrow">YOUR THOUGHTFUL AI WORKSPACE</p>
        <h1>{mode === "sign-in" ? "Welcome back" : "Create your account"}</h1>
        <p className="login-subtitle">
          {mode === "sign-in"
            ? "Sign in to pick up where your ideas left off."
            : "A clear space for curious conversations."}
        </p>

        {!supabase ? (
          <SetupNotice />
        ) : (
          <>
            <div className="auth-tabs" role="tablist" aria-label="Authentication">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "sign-in"}
                className={mode === "sign-in" ? "active" : ""}
                onClick={() => setMode("sign-in")}
              >
                Sign in
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "sign-up"}
                className={mode === "sign-up" ? "active" : ""}
                onClick={() => setMode("sign-up")}
              >
                Sign up
              </button>
            </div>
            <form className="login-form" onSubmit={submit}>
              <label htmlFor="email">Email address</label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                required
              />
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={8}
                placeholder="At least 8 characters"
                required
              />
              {error && <p className="form-message error" role="alert">{error}</p>}
              {notice && <p className="form-message success" role="status">{notice}</p>}
              <button className="primary-button login-submit" type="submit" disabled={busy}>
                {busy ? "Please wait…" : mode === "sign-in" ? "Sign in" : "Create account"}
                {!busy && <ArrowRight size={17} aria-hidden="true" />}
              </button>
            </form>
          </>
        )}
        <p className="login-footnote">
          <KeyRound size={14} aria-hidden="true" />
          Your conversations are private to your account.
        </p>
      </section>
    </main>
  );
}
