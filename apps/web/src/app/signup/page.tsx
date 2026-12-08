"use client";

import { ApiError, isAuthenticated, signup } from "@fivo/api";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import {
  AuthError,
  AuthField,
  AuthShell,
  AuthSubmit,
} from "@/components/auth-shell";
import { GoogleSignInButton } from "@/components/google-sign-in-button";
import { clearAccountState } from "@/lib/account-state";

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

export default function SignupPage() {
  // useSearchParams needs a Suspense boundary above it to prerender.
  return (
    <Suspense>
      <SignupForm />
    </Suspense>
  );
}

function SignupForm() {
  const router = useRouter();
  // "Create your account" on the demo card leads here with ?from=demo.
  const fromDemo = useSearchParams().get("from") === "demo";
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Someone signed in has no use for this page, except a visitor in the
    // demo: they are signed in to a sample account and came here from it
    // to make a real one.
    if (isAuthenticated() && !fromDemo) router.replace("/app");
  }, [router, fromDemo]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await signup({
        email,
        password,
        first_name: firstName,
        last_name: lastName,
        preferred_currency: "USD",
      });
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
      title="Create your account"
      subtitle={
        fromDemo
          ? "A new account of your own. It starts empty: the demo's sample data stays in the demo."
          : "Start tracking your finances with voice in seconds."
      }
      alt={{
        prompt: "Already have an account?",
        linkText: "Sign in",
        href: "/login",
      }}
    >
      <form onSubmit={onSubmit} className="space-y-5">
        <div className="grid grid-cols-2 gap-4">
          <AuthField
            label="First name"
            type="text"
            required
            autoComplete="given-name"
            value={firstName}
            onChange={(e) => setFirstName(e.target.value)}
            disabled={loading}
            placeholder="Jane"
          />
          <AuthField
            label="Last name"
            type="text"
            required
            autoComplete="family-name"
            value={lastName}
            onChange={(e) => setLastName(e.target.value)}
            disabled={loading}
            placeholder="Doe"
          />
        </div>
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
          minLength={8}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          disabled={loading}
          placeholder="At least 8 characters"
        />
        <AuthError message={error} />
        <AuthSubmit loading={loading}>Create account</AuthSubmit>
      </form>

      <GoogleDivider />
      <GoogleSignInButton
        label="Sign up with Google"
        onSuccess={() => router.replace("/app")}
      />
    </AuthShell>
  );
}
