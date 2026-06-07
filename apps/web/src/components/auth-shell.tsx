"use client";

import Link from "next/link";
import { useState } from "react";

export function AuthShell({
  title,
  subtitle,
  children,
  alt,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  alt: { prompt: string; linkText: string; href: string };
}) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-surface-container-lowest px-6">
      <div className="w-full max-w-md">
        <Link
          href="/app"
          aria-label="Fivo home"
          className="flex items-center gap-3 mb-12 justify-center group"
        >
          <div className="w-12 h-12 rounded-xl overflow-hidden shadow-lg shadow-primary/20 group-hover:scale-[1.04] transition-transform">
            <svg viewBox="0 0 32 32" width="48" height="48" aria-hidden>
              <defs>
                <linearGradient id="auth-brand-bg" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0" stopColor="#1E3A33" />
                  <stop offset="1" stopColor="#0C1311" />
                </linearGradient>
              </defs>
              <rect width="32" height="32" rx="7" fill="url(#auth-brand-bg)" />
              <rect x="5.75"  y="11.3" width="3" height="9.4"   rx="1.5" fill="#86D5C1" />
              <rect x="10.13" y="8.8"  width="3" height="14.4"  rx="1.5" fill="#86D5C1" />
              <rect x="14.5"  y="6"    width="3" height="20"    rx="1.5" fill="#F2EFE4" />
              <rect x="18.88" y="8.2"  width="3" height="15.6"  rx="1.5" fill="#86D5C1" />
              <rect x="23.25" y="10.4" width="3" height="11.25" rx="1.5" fill="#86D5C1" />
            </svg>
          </div>
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-primary font-headline">
              Fivo
            </h1>
            <p className="text-[10px] text-outline uppercase tracking-[0.2em] font-medium">
              Voice Finance
            </p>
          </div>
        </Link>

        <div className="bg-surface rounded-3xl border border-outline-variant/40 p-10 shadow-2xl">
          <h2 className="text-3xl font-bold font-headline text-on-surface mb-2 tracking-tight">
            {title}
          </h2>
          <p className="text-on-surface-variant text-sm mb-8">{subtitle}</p>
          {children}
        </div>

        <p className="text-center text-sm text-on-surface-variant mt-8">
          {alt.prompt}{" "}
          <Link
            href={alt.href}
            className="text-primary font-semibold hover:underline"
          >
            {alt.linkText}
          </Link>
        </p>
      </div>
    </div>
  );
}

export function AuthField({
  label,
  type,
  ...props
}: { label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const isPassword = type === "password";
  const [revealed, setRevealed] = useState(false);
  const inputType = isPassword ? (revealed ? "text" : "password") : type;
  return (
    <label className="block">
      <span className="text-xs text-on-surface-variant uppercase tracking-widest font-label mb-2 inline-block">
        {label}
      </span>
      <div className="relative">
        <input
          {...props}
          type={inputType}
          className={`w-full bg-surface-container-low border border-outline-variant/50 rounded-xl px-4 py-3 text-on-surface text-base focus:ring-2 focus:ring-primary/40 focus:border-primary/40 placeholder:text-outline transition-all outline-none disabled:opacity-50 ${isPassword ? "pr-12" : ""}`}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setRevealed((v) => !v)}
            aria-label={revealed ? `Hide ${label}` : `Show ${label}`}
            tabIndex={-1}
            className="absolute inset-y-0 right-0 px-3 flex items-center text-on-surface-variant hover:text-on-surface"
          >
            <span
              className="material-symbols-outlined text-[20px]"
              aria-hidden
            >
              {revealed ? "visibility_off" : "visibility"}
            </span>
          </button>
        )}
      </div>
    </label>
  );
}

export function AuthSubmit({
  loading,
  children,
}: {
  loading: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="submit"
      disabled={loading}
      className="w-full bg-gradient-to-br from-primary to-primary-container text-on-primary-container font-semibold font-headline rounded-2xl py-4 hover:scale-[1.02] active:scale-95 disabled:scale-100 disabled:opacity-60 transition-all cursor-pointer disabled:cursor-wait"
      style={{ boxShadow: "var(--shadow-3)" }}
    >
      {loading ? "Just a moment…" : children}
    </button>
  );
}

export function AuthError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="bg-error/10 border border-error/30 rounded-xl px-4 py-3 text-sm text-error font-medium">
      {message}
    </div>
  );
}
