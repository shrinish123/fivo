"use client";

import Link from "next/link";
import { useState } from "react";

import { BrandMark } from "./brand-mark";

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
    <div className="min-h-screen flex items-center justify-center bg-background px-6">
      <div className="w-full max-w-md">
        <Link
          href="/"
          aria-label="Fivo home"
          className="mb-10 flex justify-center"
        >
          <BrandMark size={32} />
        </Link>

        <div className="bg-surface-container rounded-xl border border-outline-variant p-8 md:p-10">
          <h2 className="text-[1.9rem] font-medium font-headline text-on-surface mb-2 tracking-[-0.04em]">
            {title}
          </h2>
          <p className="text-on-surface-variant text-sm mb-8">{subtitle}</p>
          {children}
        </div>

        <p className="text-center text-sm text-on-surface-variant mt-8">
          {alt.prompt}{" "}
          <Link
            href={alt.href}
            className="text-on-surface font-medium underline underline-offset-4 decoration-outline hover:decoration-on-surface"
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
      <span className="text-[13px] text-on-surface-variant font-label mb-1.5 inline-block">
        {label}
      </span>
      <div className="relative">
        <input
          {...props}
          type={inputType}
          className={`w-full bg-surface-container border border-outline-variant rounded-md px-3.5 py-2.5 text-on-surface text-[15px] focus:border-outline placeholder:text-on-surface-muted transition-colors outline-none disabled:opacity-50 ${isPassword ? "pr-12" : ""}`}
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
      className="w-full bg-on-surface text-surface font-medium font-headline rounded-md py-2.5 text-[15px] hover:opacity-90 active:scale-[0.99] disabled:opacity-60 transition cursor-pointer disabled:cursor-wait"
    >
      {loading ? "Just a moment…" : children}
    </button>
  );
}

export function AuthError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="bg-error-container border border-error/30 rounded-md px-3.5 py-2.5 text-sm text-on-error-container">
      {message}
    </div>
  );
}
