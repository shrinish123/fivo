"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useVoice } from "./voice-provider";

// All dashboard pages live under /app/* after the marketing-site move.
// Linking to bare /transactions etc. used to work when the dashboard was
// at the root; it now resolves to the marketing site (no such route)
// and Next falls back to / — which is why clicking Recurring on prod
// silently sent users to the landing page.
const navItems = [
  { href: "/app", icon: "home", label: "Home" },
  { href: "/app/assistant", icon: "settings_voice", label: "Assistant" },
  { href: "/app/transactions", icon: "swap_horiz", label: "Transactions" },
  { href: "/app/recurring", icon: "event_repeat", label: "Recurring" },
  { href: "/app/analytics", icon: "analytics", label: "Analytics" },
  { href: "/app/profile", icon: "person", label: "Profile" },
  { href: "/app/settings", icon: "settings", label: "Settings" },
];

export function SideNav() {
  const pathname = usePathname();
  const { openVoice } = useVoice();

  return (
    <aside
      className="fixed left-0 top-0 h-screen w-64 flex flex-col py-8 px-4 z-40 bg-surface-container-lowest border-r border-outline-variant"
      style={{ boxShadow: "var(--shadow-nav)" }}
    >
      {/* Logo — links back to the dashboard home */}
      <Link
        href="/app"
        aria-label="Fivo home"
        className="mb-12 px-4 flex items-center gap-3 group"
      >
        <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-primary to-primary-container flex items-center justify-center shadow-lg shadow-primary/20 group-hover:scale-[1.04] transition-transform">
          <span
            className="material-symbols-outlined text-on-primary-container"
            style={{ fontVariationSettings: "'FILL' 1" }}
          >
            graphic_eq
          </span>
        </div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-primary font-headline">
            Fivo
          </h1>
          <p className="text-[10px] text-outline uppercase tracking-[0.2em] font-medium">
            Voice Finance
          </p>
        </div>
      </Link>

      {/* Navigation */}
      <nav className="flex-1 space-y-2">
        {navItems.map((item) => {
          const isActive = pathname === item.href;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-center gap-4 px-4 py-3 rounded-xl transition-all duration-300 group ${
                isActive
                  ? "text-primary font-bold border-r-2 border-primary bg-gradient-to-r from-primary/10 to-transparent"
                  : "text-on-surface-variant hover:text-on-surface hover:bg-surface-container-low"
              }`}
            >
              <span
                className="material-symbols-outlined group-hover:scale-110 transition-transform"
                style={
                  isActive
                    ? { fontVariationSettings: "'FILL' 1" }
                    : undefined
                }
              >
                {item.icon}
              </span>
              <span className="font-headline font-medium tracking-tight text-sm">
                {item.label}
              </span>
            </Link>
          );
        })}
      </nav>

      {/* Voice FAB */}
      <div className="mt-auto px-2">
        <button
          onClick={() => openVoice()}
          className="w-full bg-gradient-to-br from-primary to-primary-container p-4 rounded-2xl flex items-center justify-center gap-3 hover:scale-[1.02] active:scale-95 transition-all group overflow-hidden relative cursor-pointer"
          style={{ boxShadow: "var(--shadow-3)" }}
        >
          <div className="absolute inset-0 bg-white/10 opacity-0 group-hover:opacity-100 transition-opacity" />
          <span
            className="material-symbols-outlined text-on-primary-container text-2xl"
            style={{ fontVariationSettings: "'FILL' 1" }}
          >
            mic
          </span>
          <span className="text-on-primary-container font-bold font-headline">
            Ask Fivo
          </span>
        </button>
      </div>
    </aside>
  );
}
