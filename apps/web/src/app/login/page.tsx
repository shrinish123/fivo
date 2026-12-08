"use client";

import { ApiError, isAuthenticated, login } from "@fivo/api";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import {
  AuthError,
  AuthField,
  AuthShell,
  AuthSubmit,
} from "@/components/auth-shell";
import { GoogleSignInButton } from "@/components/google-sign-in-button";
import { clearAccountState, inDemoSession } from "@/lib/account-state";
import { TryDemoButton } from "@/components/try-demo-button";

function GoogleDivider() {
  return (
    <div className="flex items-center gap-3 my-6">
      <div className="flex-1 h-px bg-outline-variant/30" />
      <span className="text-[10px] uppercase tracking-widest font-bold text-on-surface-variant">
        or
      </span>
      <div className="flex-1 h-px bg-outline-variant/30" />
    </div>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Someone signed in has no use for this page, except a visitor in the
    // demo, who is signed in to a sample account and may have a real one.
    if (isAuthenticated() && !inDemoSession()) router.replace("/app");
  }, [router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await login({ email, password });
      clearAccountState();
      router.replace("/app");
    } catch (err) {
      if (err instanceof ApiError) setError(err.message);
      else setError("Something went wrong. Try again.");
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to take command of your finances."
      alt={{
        prompt: "New here?",
        linkText: "Create an account",
        href: "/signup",
      }}
    >
      <form onSubmit={onSubmit} className="space-y-5">
        <AuthField
          label="Email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          disabled={loading}
          placeholder="you@example.com"
        />
        <AuthField
          label="Password"
          type="password"
          required
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          disabled={loading}
          placeholder="••••••••"
        />
        <AuthError message={error} />
        <AuthSubmit loading={loading}>Sign in</AuthSubmit>
      </form>

      <GoogleDivider />
      <GoogleSignInButton
        label="Sign in with Google"
        onSuccess={() => router.replace("/app")}
      />

      <p className="ui-meta mt-6 text-center">
        Just looking?{" "}
        <TryDemoButton className="font-medium text-on-surface underline-offset-4 hover:underline">
          Try the demo, no signup
        </TryDemoButton>
      </p>
    </AuthShell>
  );
}
