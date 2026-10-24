"use client";

import { logout, type LenderDue } from "@fivo/api";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthGuard } from "@/components/auth-guard";
import { BrandMark } from "@/components/brand-mark";
import { UserProvider, useUser } from "@/components/user-provider";

/** Page frame for the lender pages: brand, who's signed in, sign out. */
export function LenderShell({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <UserProvider>
        <div className="min-h-dvh bg-background text-[14px]">
          <Header />
          <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">{children}</main>
        </div>
      </UserProvider>
    </AuthGuard>
  );
}

function Header() {
  const { user } = useUser();
  const router = useRouter();
  return (
    <header className="flex h-14 items-center justify-between border-b border-outline-variant px-4 sm:px-6">
      <Link href="/lender" className="flex items-center gap-2" aria-label="Lender view">
        <BrandMark size={24} />
        <span className="ui-chip">for lenders</span>
      </Link>
      <div className="flex items-center gap-2">
        {user?.is_demo && <span className="ui-chip">Demo</span>}
        <span className="ui-meta hidden sm:inline">
          {user ? `${user.first_name} · ${user.last_name}` : ""}
        </span>
        <button
          type="button"
          onClick={() => {
            logout();
            router.push("/");
          }}
          className="ui-btn ui-btn-ghost ui-btn-sm"
        >
          Sign out
        </button>
      </div>
    </header>
  );
}

export function money(amount: number): string {
  return `₹${Math.round(amount).toLocaleString("en-IN")}`;
}

export function pct(ratio: number | null): string {
  return ratio == null ? "—" : `${Math.round(ratio * 100)}%`;
}

export function flagTone(severity: "high" | "medium" | "info"): string {
  if (severity === "high") return "!border-error/40 !text-error";
  if (severity === "medium") return "!border-tertiary/40 !text-tertiary";
  return "";
}

/** The overdue one first, else the soonest. */
export function nearestDue(dues: LenderDue[]): LenderDue | null {
  if (dues.length === 0) return null;
  return [...dues].sort((a, b) => a.days_until_due - b.days_until_due)[0];
}
