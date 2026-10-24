"use client";

import type { CallKind } from "@fivo/api";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { AuthGuard } from "@/components/auth-guard";
import { BrandMark } from "@/components/brand-mark";
import { UserProvider } from "@/components/user-provider";
import { WebCallPanel } from "@/components/web-call-panel";

export default function TalkPage() {
  return (
    <AuthGuard>
      <UserProvider>
        <div className="flex min-h-dvh flex-col bg-background text-[14px]">
          <header className="flex h-14 items-center justify-between border-b border-outline-variant px-4 sm:px-6">
            <Link href="/app" aria-label="Back to Fivo">
              <BrandMark size={24} />
            </Link>
            <Link href="/app/calls" className="ui-btn ui-btn-ghost ui-btn-sm">
              Past calls
            </Link>
          </header>
          <main className="flex flex-1 flex-col items-center justify-center px-4 py-10">
            {/* useSearchParams needs a Suspense boundary under static export. */}
            <Suspense fallback={<WebCallPanel />}>
              <PanelFromQuery />
            </Suspense>
          </main>
        </div>
      </UserProvider>
    </AuthGuard>
  );
}

/** `/talk?kind=review` / `?kind=reminder` open on that kind of call. */
function PanelFromQuery() {
  const param = useSearchParams().get("kind");
  const kind: CallKind = param === "review" || param === "reminder" ? param : "daily";

  return <WebCallPanel key={kind} initialKind={kind} />;
}
