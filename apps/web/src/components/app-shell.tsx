"use client";

import { usePathname } from "next/navigation";
import { useState } from "react";

import { SideNav } from "./side-nav";
import { TopNav } from "./top-nav";

/**
 * Dashboard chrome: side nav + top bar around the page. From md up the
 * side nav is pinned; below that it's a drawer opened from the top bar.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  // The page the drawer was opened on: following a link changes the
  // path, which closes it without an effect.
  const [openedOn, setOpenedOn] = useState<string | null>(null);
  const navOpen = openedOn === pathname;

  return (
    <div className="min-h-screen bg-background">
      <SideNav open={navOpen} onClose={() => setOpenedOn(null)} />
      <TopNav onOpenNav={() => setOpenedOn(pathname)} />
      <main className="mt-14 min-h-[calc(100vh-3.5rem)] px-4 py-5 text-[14px] md:ml-56 md:px-8 md:py-6">
        {children}
      </main>
    </div>
  );
}
