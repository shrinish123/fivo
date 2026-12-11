"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrandMark } from "./brand-mark";
import { useVoice } from "./voice-provider";

// All dashboard pages live under /app/* after the marketing-site move.
// Linking to bare /transactions etc. used to work when the dashboard was
// at the root; it now resolves to the marketing site (no such route)
// and Next falls back to / — which is why clicking Recurring on prod
// silently sent users to the landing page.
const navItems = [
  { href: "/app", icon: "home", label: "Home" },
  { href: "/app/agent", icon: "auto_awesome", label: "Agent" },
  { href: "/app/transactions", icon: "swap_horiz", label: "Transactions" },
  { href: "/app/recurring", icon: "event_repeat", label: "Recurring" },
  { href: "/app/loans", icon: "account_balance", label: "Loans & cards" },
  { href: "/app/calls", icon: "call", label: "Calls" },
  { href: "/app/analytics", icon: "analytics", label: "Analytics" },
  { href: "/app/profile", icon: "person", label: "Profile" },
  { href: "/app/settings", icon: "settings", label: "Settings" },
];

/** Usual Next trailing-slash variants count as the same page. */
function isActivePath(pathname: string, href: string): boolean {
  const p = pathname.replace(/\/$/, "") || "/";
  return p === href;
}

/** Pinned from md up; below that a drawer the top bar opens. */
export function SideNav({ open, onClose }: { open: boolean; onClose: () => void }) {
  const pathname = usePathname();
  const { openVoice } = useVoice();

  return (
    <>
      {open && (
        <div
          aria-hidden
          onClick={onClose}
          className="fixed inset-0 z-40 bg-black/50 md:hidden"
        />
      )}
      <aside
        className={`shell-side fixed left-0 top-0 z-50 flex h-screen w-56 flex-col border-r border-outline-variant bg-background px-2.5 pb-4 transition-transform duration-200 md:z-40 md:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Logo — links back to the dashboard home */}
        <div className="flex h-14 shrink-0 items-center justify-between px-2.5">
          <Link href="/app" aria-label="Fivo home">
            <BrandMark size={24} />
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close menu"
            className="text-on-surface-variant hover:text-on-surface md:hidden"
          >
            <span className="material-symbols-outlined" aria-hidden>close</span>
          </button>
        </div>

        {/* Navigation */}
        <nav className="mt-3 flex-1 space-y-px">
          {navItems.map((item) => {
            const isActive = isActivePath(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                className={`flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13.5px] transition-colors duration-150 ${
                  isActive
                    ? "bg-surface-container-high font-medium text-on-surface"
                    : "text-on-surface-variant hover:bg-surface-container-high/60 hover:text-on-surface"
                }`}
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden>{item.icon}</span>
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* Voice: the primary action. Ink on the light theme; on the dark
            one a raised dark surface, since an ink (near-white) block was
            the brightest thing on the page. The green mic is the accent. */}
        <button
          onClick={() => {
            onClose();
            openVoice();
          }}
          className="ui-btn ui-btn-secondary w-full justify-between !pr-1.5"
        >
          Ask Fivo
          <span className="flex size-6 items-center justify-center rounded bg-primary text-on-primary">
            <span className="material-symbols-outlined !text-[15px]" aria-hidden>mic</span>
          </span>
        </button>
      </aside>
    </>
  );
}
