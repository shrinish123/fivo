"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useUser } from "./user-provider";

export function TopNav() {
  const { user, logout } = useUser();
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
    <header className="fixed top-0 right-0 w-[calc(100%-16rem)] h-20 bg-background/80 backdrop-blur-xl flex items-center justify-between px-10 z-40 border-b border-outline-variant/30">
      {/* Search */}
      <div className="flex-1 max-w-xl">
        <div className="relative group">
          <span className="material-symbols-outlined absolute left-4 top-1/2 -translate-y-1/2 text-outline group-focus-within:text-primary transition-colors">
            search
          </span>
          <input
            type="text"
            placeholder="Search transactions, categories, or voice notes..."
            className="w-full bg-surface-container-high border-none rounded-xl py-2.5 pl-12 pr-4 text-sm font-body text-on-surface focus:ring-1 focus:ring-primary/50 placeholder:text-outline transition-all outline-none"
          />
        </div>
      </div>

      {/* Right actions */}
      <div className="flex items-center gap-6">
        {/* Notifications */}
        <div className="relative" ref={notifRef}>
          <button
            onClick={() => setNotifOpen((v) => !v)}
            aria-label="Notifications"
            data-testid="topnav-notifications"
            className="relative text-outline hover:text-on-surface transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined">notifications</span>
          </button>
          {notifOpen && (
            <div
              data-testid="notifications-popover"
              className="absolute right-0 top-12 w-80 bg-surface-container border border-outline-variant/50 rounded-2xl shadow-2xl p-5 z-50"
            >
              <div className="flex items-center justify-between mb-3">
                <p className="text-sm font-bold">Notifications</p>
                <span className="text-[10px] uppercase font-bold tracking-widest text-on-surface-variant">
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
          className="text-outline hover:text-on-surface transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined">settings</span>
        </Link>

        <div className="h-8 w-[1px] bg-outline-variant/30" />

        {/* Profile */}
        <Link
          href="/app/profile"
          aria-label="Open profile"
          data-testid="topnav-profile"
          className="flex items-center gap-3 pl-2 group cursor-pointer"
        >
          <div className="text-right">
            <p className="text-sm font-semibold text-on-surface group-hover:text-primary transition-colors">
              {fullName}
            </p>
            <p className="text-[10px] text-outline uppercase tracking-wider">
              {tierLabel}
            </p>
          </div>
          <div className="w-10 h-10 rounded-full bg-gradient-to-br from-primary to-primary-container border-2 border-outline-variant/30 flex items-center justify-center group-hover:scale-105 transition-transform">
            <span className="text-on-primary-container font-headline font-bold text-sm">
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
          className="text-outline hover:text-error transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined">logout</span>
        </button>
      </div>
    </header>
  );
}
