"use client";

import { useSearchStore } from "@fivo/store";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { BrandMark } from "./brand-mark";
import { useUser } from "./user-provider";
import { useVoice } from "./voice-provider";

export function TopNav({ onOpenNav }: { onOpenNav: () => void }) {
  const router = useRouter();
  const onTransactions = (usePathname() ?? "").startsWith("/app/transactions");
  const query = useSearchStore((s) => s.query);
  const setQuery = useSearchStore((s) => s.setQuery);
  const { user, logout } = useUser();
  const { openVoice } = useVoice();
  const fullName = user?.full_name ?? "—";
  const tierLabel = user ? `${user.tier} tier` : "loading…";
  const [notifOpen, setNotifOpen] = useState(false);
  const notifRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!notifOpen) return;
    const close = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [notifOpen]);

  return (
    <header className="fixed top-0 right-0 left-0 md:left-56 h-14 bg-background/90 backdrop-blur-md flex items-center justify-between gap-3 px-4 md:px-8 z-30 border-b border-outline-variant">
      {/* Phone: menu + logo stand in for the side nav */}
      <div className="flex items-center gap-3 md:hidden">
        <button
          type="button"
          onClick={onOpenNav}
          aria-label="Open menu"
          data-testid="topnav-menu"
          className="text-on-surface-variant hover:text-on-surface"
        >
          <span className="material-symbols-outlined" aria-hidden>menu</span>
        </button>
        <Link href="/app" aria-label="Fivo home">
          <BrandMark size={22} />
        </Link>
      </div>

      {/* Search: filters the Transactions list as you type there; from
          any other page, Enter goes to it with the search applied. */}
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          if (!onTransactions) router.push("/app/transactions");
        }}
        className="hidden md:block flex-1 max-w-md"
      >
        <div className="relative group">
          <span className="material-symbols-outlined absolute left-2.5 top-1/2 -translate-y-1/2 text-[18px] text-on-surface-muted group-focus-within:text-on-surface transition-colors" aria-hidden>
            search
          </span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search transactions"
            placeholder="Search transactions by merchant or note"
            data-testid="topnav-search"
            className="ui-input !pl-9 text-[13.5px] placeholder:text-on-surface-muted"
          />
        </div>
      </form>

      {/* Right actions */}
      <div className="flex items-center gap-3 md:gap-4">
        {user?.is_demo && (
          <span className="flex items-center gap-2" data-testid="topnav-demo">
            <span className="ui-chip" title="A sample account, wiped 24 hours after it was made">
              Demo
            </span>
            <Link href="/talk" className="ui-btn ui-btn-primary ui-btn-sm hidden md:inline-flex">
              <span className="material-symbols-outlined" aria-hidden>call</span>
              Talk to Fivo
            </Link>
          </span>
        )}
        <button
          type="button"
          onClick={() => openVoice()}
          aria-label="Ask Fivo"
          className="flex size-8 items-center justify-center rounded-md bg-primary text-on-primary md:hidden"
        >
          <span className="material-symbols-outlined !text-[18px]" aria-hidden>mic</span>
        </button>

        {/* Notifications */}
        <div className="relative" ref={notifRef}>
          <button
            onClick={() => setNotifOpen((v) => !v)}
            aria-label="Notifications"
            data-testid="topnav-notifications"
            className="relative text-on-surface-muted hover:text-on-surface transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined" aria-hidden>notifications</span>
          </button>
          {notifOpen && (
            <div
              data-testid="notifications-popover"
              className="absolute right-0 top-10 w-80 bg-surface-container border border-outline-variant rounded-lg p-5 z-50"
              style={{ boxShadow: "var(--shadow-3)" }}
            >
              <div className="flex items-center justify-between mb-3">
                <p className="text-sm font-medium">Notifications</p>
                <span className="text-[11px] uppercase tracking-[0.08em] text-on-surface-variant">
                  Inbox
                </span>
              </div>
              <p className="text-xs text-on-surface-variant leading-relaxed">
                You&apos;re all caught up. Insight digests and budget alerts
                will show up here once enabled.
              </p>
            </div>
          )}
        </div>

        {/* Settings */}
        <Link
          href="/app/settings"
          aria-label="Settings"
          data-testid="topnav-settings"
          className="text-on-surface-muted hover:text-on-surface transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined" aria-hidden>settings</span>
        </Link>

        <div className="hidden md:block h-6 w-px bg-outline-variant" />

        {/* Profile */}
        {/* Named by what it shows (the user's name) plus "Open profile",
            so someone using voice control can say the name they see. */}
        <Link
          href="/app/profile"
          data-testid="topnav-profile"
          className="flex items-center gap-3 md:pl-2 group cursor-pointer"
        >
          <span className="sr-only">Open profile:</span>
          <div className="hidden md:block text-right">
            <p className="text-sm font-medium text-on-surface group-hover:opacity-70 transition-opacity">
              {fullName}
            </p>
            <p className="text-[11px] text-on-surface-muted capitalize">
              {tierLabel}
            </p>
          </div>
          <div
            className="w-8 h-8 rounded-full bg-primary-container border border-outline-variant flex items-center justify-center"
            aria-hidden
          >
            <span className="text-on-primary-container font-headline font-semibold text-xs">
              {user?.first_name?.[0]?.toUpperCase() ?? ""}
              {user?.last_name?.[0]?.toUpperCase() ?? ""}
            </span>
          </div>
        </Link>

        <button
          onClick={logout}
          title="Sign out"
          aria-label="Sign out"
          data-testid="topnav-logout"
          className="hidden md:block text-on-surface-muted hover:text-error transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined" aria-hidden>logout</span>
        </button>
      </div>
    </header>
  );
}
