"use client";

import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import { useTheme } from "@/components/theme-provider";

import { Icon } from "./_landing-icons";

const LINKS = [
  { href: "#calls", label: "The calls" },
  { href: "#borrowers", label: "Borrowers" },
  { href: "#lenders", label: "Lenders" },
  { href: "#privacy", label: "Privacy" },
];

/** Sticky top bar: brand + links left, sign-in and CTAs right. Below md
 * the links fold into a dropdown sheet. */
export function LandingNav() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header className="sticky top-0 z-40 border-b border-[var(--fl-line)] bg-[var(--fl-bg)]/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-[77rem] items-center gap-8 px-4 md:px-6">
        <BrandMark />
        <nav aria-label="Primary" className="hidden items-center gap-7 md:flex">
          {LINKS.map((l) => (
            <a
              key={l.href}
              href={l.href}
              className="text-[15px] text-[var(--fl-ink)] transition-opacity duration-300 hover:opacity-60"
            >
              {l.label}
            </a>
          ))}
        </nav>
        <div className="ml-auto hidden items-center gap-3 md:flex">
          <ThemeToggle />
          <Link
            href="/login"
            className="px-2 text-[15px] text-[var(--fl-ink)] transition-opacity duration-300 hover:opacity-60"
          >
            Sign in
          </Link>
          <a href="#lenders" className="fl-btn fl-btn-outline !py-2 !text-[14px]">
            For lenders
          </a>
          <Link href="/signup" className="fl-btn fl-btn-primary !py-2 !text-[14px]">
            Get started free
          </Link>
        </div>
        <div className="ml-auto flex items-center gap-1 md:hidden">
          <ThemeToggle />
          <button
            type="button"
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="relative h-10 w-10"
          >
            <span
              className={`absolute left-1/2 top-1/2 h-px w-5 -translate-x-1/2 bg-[var(--fl-ink)] transition-transform duration-300 ${open ? "rotate-45" : "-translate-y-[5px]"}`}
            />
            <span
              className={`absolute left-1/2 top-1/2 h-px w-5 -translate-x-1/2 bg-[var(--fl-ink)] transition-transform duration-300 ${open ? "-rotate-45" : "translate-y-[5px]"}`}
            />
          </button>
        </div>
      </div>

      {open && (
        <div className="border-t border-[var(--fl-line)] bg-[var(--fl-bg)] px-4 pb-6 pt-2 md:hidden">
          {[...LINKS, { href: "/login", label: "Sign in" }].map((l) => (
            <a
              key={l.href}
              href={l.href}
              onClick={() => setOpen(false)}
              className="block border-b border-[var(--fl-line)] py-3.5 text-[17px]"
            >
              {l.label}
            </a>
          ))}
          <Link href="/signup" className="fl-btn fl-btn-primary mt-5 w-full justify-center">
            Get started free
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </Link>
        </div>
      )}
    </header>
  );
}

/** Light / dark switch for visitors who aren't signed in. Saves the same
 * choice as Settings → Appearance. The icon is picked in CSS from the
 * <html> class, so it is right on first paint; the label reads the same
 * class once hydrated. */
function subscribeToThemeClass(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}

function ThemeToggle() {
  const { setTheme } = useTheme();
  const dark = useSyncExternalStore(
    subscribeToThemeClass,
    () => document.documentElement.classList.contains("dark"),
    () => false,
  );

  const label = dark ? "Switch to light theme" : "Switch to dark theme";
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className="inline-flex h-9 w-9 items-center justify-center rounded-md text-[var(--fl-ink)] transition-colors duration-300 hover:bg-[var(--fl-line)]"
    >
      <Icon name="moon" size={18} className="fl-theme-moon" />
      <Icon name="sun" size={18} className="fl-theme-sun" />
    </button>
  );
}

export function BrandMark() {
  return (
    <Link href="/" className="inline-flex shrink-0 items-center gap-2" aria-label="Fivo home">
      <svg width={26} height={26} viewBox="0 0 32 32" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#121212" className="fl-brand-tile" />
        <rect x="5.75" y="11.3" width="3" height="9.4" rx="1.5" fill="#E4F4EC" />
        <rect x="10.13" y="8.8" width="3" height="14.4" rx="1.5" fill="#E4F4EC" />
        <rect x="14.5" y="6" width="3" height="20" rx="1.5" fill="#0E9F6E" />
        <rect x="18.88" y="8.2" width="3" height="15.6" rx="1.5" fill="#E4F4EC" />
        <rect x="23.25" y="10.4" width="3" height="11.25" rx="1.5" fill="#E4F4EC" />
      </svg>
      <span className="text-[21px] font-semibold tracking-[-0.04em]">fivo</span>
    </Link>
  );
}
