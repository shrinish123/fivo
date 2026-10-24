"use client";

import { isAuthenticated } from "@fivo/api";
import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

// The token lives in localStorage, which React treats as an external store.
// There is nothing to subscribe to — the value only changes via login/logout,
// both of which navigate — so the subscribe callback is a no-op.
const subscribe = () => () => {};

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  // Reading the store during render (rather than setting state from an
  // effect) means an authenticated user renders children on the very first
  // client pass instead of rendering null and re-rendering. The server
  // snapshot is `false` so SSR output stays deterministic; React re-reads
  // after hydration.
  const authed = useSyncExternalStore(subscribe, isAuthenticated, () => false);

  useEffect(() => {
    // Check the real store, not `authed`: on the hydration commit `authed`
    // is still the server snapshot (false), so redirecting on it bounced
    // every deep link (/app/transactions/) to /login → /app.
    if (!isAuthenticated()) router.replace("/login");
  }, [authed, router]);

  if (!authed) return null;
  return <>{children}</>;
}
